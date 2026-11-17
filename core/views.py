from datetime import timedelta
import logging
from pathlib import Path
from uuid import uuid4

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, F, OuterRef, Prefetch, Q, Subquery
from django.http import HttpResponse, JsonResponse
from django.core.paginator import Paginator
from django.utils import timezone
from django.utils.text import get_valid_filename
from django.views.decorators.http import require_GET, require_POST

from .models import (
    Curso, Atividade, Projeto, Disciplina, ParticipacaoProjeto, Avaliacao,
    Turma, ParticipacaoTurma, ConviteTurma, Notificacao,
    PublicacaoTurma, ComentarioTurma,
)
from .decorators import autenticacao_obrigatoria, area_obrigatoria, areas_obrigatorias
from .supabase_storage import (
    SupabaseStorageError,
    baixar_arquivo as storage_baixar_arquivo,
    excluir_arquivo as storage_excluir_arquivo,
    enviar_arquivo as storage_enviar_arquivo,
)
from .forms import (
    DisciplinaForm,
    AtividadesForm,
    ProjetoForm,
    ParticipacaoProjetoForm,
    AvaliacaoForm,
    LancarNotaForm,
    TurmaForm,
    BuscaUsuarioTurmaForm,
    EnviarConviteTurmaForm,
    PublicacaoTurmaForm,
    ComentarioTurmaForm,
)
from decimal import Decimal, ROUND_HALF_UP

User = get_user_model()
logger = logging.getLogger(__name__)

TIPOS_ARQUIVO_PUBLICACAO = {
    '.pdf': 'application/pdf',
    '.pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
}



AREA_TEMPLATE_PREFIX = {
    'admin': 'admin',
    'contabeis': 'contabeis',
    'agro': 'agronomico',
}


def get_template(usuario, view_name):
    """
    Retorna a lista de candidatos a template para uma view genérica do
    core, na ordem: template específico da área do usuário -> template
    genérico do core (fallback, usado enquanto a área ainda não tem
    tela própria).

    Ex.: get_template(usuario_do_agro, 'atividade_list')
         -> ['agronomico/atividade_list.html', 'core/atividade_list.html']
    """


    curso = getattr(usuario, 'curso', None)
    slug = getattr(curso, 'slug', None)
    prefixo = AREA_TEMPLATE_PREFIX.get(slug)


    candidatos=[]
    if prefixo:
        candidatos.append(f'{prefixo}/{view_name}.html')
    candidatos.append(f'core/{view_name}.html')
    return candidatos

def index(request):
    curso = Curso.objects.all()
    context = {
        'cursos': curso
    }
    return render(request, 'index.html', context)



def get_dashboard_context (usuario):
    """
    Calcula a seção fixa do dashboard (contagens por status + próximas
    atividades) para um usuário. Deve ser chamada por qualquer view de
    dashboard de área (administraco, contabeis, agronomico) e combinada
    com o bloco condicional específico daquela área.
    """

    atividades = Atividade.objects.filter(usuario=usuario)
    contagem = {
        'pendentes': atividades.filter(status=Atividade.Status.PENDENTE).count(),
        'andamento': atividades.filter(status=Atividade.Status.ANDAMENTO).count(),
        'concluidas': atividades.filter(status=Atividade.Status.CONCLUIDA).count(),
        'atrasadas': atividades.filter(status=Atividade.Status.ATRASADA).count(),
    }
    contagem['total'] = sum(contagem.values())

    proximas_atividades = (
        atividades
        .exclude(status=Atividade.Status.CONCLUIDA)
        .order_by('prazo')[:5]
    )

    return{
        'contagem_atividades':contagem,
        'proximas_atividades': proximas_atividades,
    }


def recalcular_media_final(disciplina):
    media = disciplina.disciplinas_notas.filter(
        nota__isnull=False,
    ).aggregate(media=Avg('nota'))['media']
    disciplina.media_final = (
        media.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        if media is not None else None
    )
    disciplina.save(update_fields=['media_final'])
    return disciplina.media_final


@login_required
def calendario(request):
    """Exibe os prazos de atividades e projetos do usuário autenticado."""
    eventos = []

    atividades = (
        Atividade.objects
        .filter(usuario=request.user)
        .select_related('disciplina')
        .order_by('prazo', 'titulo')
    )
    for atividade in atividades:
        prazo_local = (
            timezone.localtime(atividade.prazo)
            if timezone.is_aware(atividade.prazo)
            else atividade.prazo
        )
        eventos.append({
            'tipo': 'atividade',
            'titulo': atividade.titulo,
            'data': prazo_local.date().isoformat(),
            'horario': prazo_local.strftime('%H:%M'),
            'status': atividade.get_status_display(),
            'status_codigo': atividade.status,
            'detalhe': ' · '.join(filter(None, [
                atividade.get_tipo_display(),
                atividade.disciplina.nome if atividade.disciplina else '',
            ])),
        })

    projetos = (
        Projeto.objects
        .filter(responsavel=request.user, prazo__isnull=False)
        .order_by('prazo', 'nome')
    )
    for projeto in projetos:
        prazo_local = (
            timezone.localtime(projeto.prazo)
            if timezone.is_aware(projeto.prazo)
            else projeto.prazo
        )
        eventos.append({
            'tipo': 'projeto',
            'titulo': projeto.nome,
            'data': prazo_local.date().isoformat(),
            'horario': prazo_local.strftime('%H:%M'),
            'status': projeto.get_status_display(),
            'status_codigo': projeto.status,
            'detalhe': f'Progresso: {projeto.progresso}%',
        })

    eventos.sort(key=lambda evento: (evento['data'], evento['horario'], evento['titulo']))
    return render(
        request,
        get_template(request.user, 'calendario'),
        {'eventos_calendario': eventos},
    )


# Turmas: regras compartilhadas no core para Agronomia, Administração e
# Ciências Contábeis; get_template() seleciona a interface de cada curso.
def _turma_do_usuario(pk, usuario):
    return get_object_or_404(
        Turma.objects.select_related('curso', 'proprietario'),
        pk=pk,
        curso=usuario.curso,
    )


def _exigir_proprietario(turma, usuario):
    if turma.proprietario_id != usuario.pk:
        raise PermissionDenied('Somente o proprietário pode gerenciar esta turma.')


def _exigir_membro_ativo(turma, usuario):
    if turma.proprietario_id == usuario.pk:
        return None
    return get_object_or_404(
        ParticipacaoTurma,
        turma=turma,
        usuario=usuario,
        status=ParticipacaoTurma.Status.ATIVA,
    )


def _atualizar_atividade_turma(turma):
    turma.save(update_fields=['atualizada_em'])


def _criar_notificacao(
    destinatario, tipo, titulo, mensagem, turma=None, convite=None, remetente=None,
    publicacao=None, comentario=None,
):
    notificacao = Notificacao.objects.create(
        destinatario=destinatario,
        remetente=remetente,
        tipo=tipo,
        titulo=titulo,
        mensagem=mensagem,
        turma=turma,
        convite=convite,
        publicacao=publicacao,
        comentario=comentario,
    )
    transaction.on_commit(
        lambda: _publicar_notificacao_websocket(notificacao),
        robust=True,
    )
    return notificacao


def _publicar_notificacao_websocket(notificacao):
    if not settings.REALTIME_NOTIFICATIONS_ENABLED:
        return
    try:
        camada = get_channel_layer()
        if camada is None:
            return
        total_nao_lidas = Notificacao.objects.filter(
            destinatario_id=notificacao.destinatario_id,
            lida=False,
        ).count()
        async_to_sync(camada.group_send)(
            f'notificacoes_usuario_{notificacao.destinatario_id}',
            {
                'type': 'notificacao.nova',
                'payload': {
                    'type': 'notification',
                    'id': notificacao.pk,
                    'title': notificacao.titulo,
                    'message': notificacao.mensagem,
                    'url': reverse('core:notificacao_abrir', args=[notificacao.pk]),
                    'mark_read_url': reverse('core:notificacao_marcar_lida', args=[notificacao.pk]),
                    'created_at': notificacao.criada_em.isoformat(),
                    'unread_count': total_nao_lidas,
                },
            },
        )
    except Exception:
        logger.exception('Não foi possível publicar a notificação pelo WebSocket.')


def _enviar_anexo_publicacao(turma, arquivo):
    nome_original = Path(arquivo.name).name
    nome_seguro = get_valid_filename(nome_original)[:255] or 'material-academico'
    extensao = Path(nome_seguro).suffix.lower()
    content_type = TIPOS_ARQUIVO_PUBLICACAO.get(extensao)
    if content_type is None:
        raise SupabaseStorageError('Formato de arquivo não permitido.')
    caminho = f'turmas/{turma.pk}/{uuid4().hex}/{nome_seguro}'
    conteudo = arquivo.read()
    storage_enviar_arquivo(caminho, conteudo, content_type)
    return {
        'arquivo_path': caminho,
        'arquivo_nome': nome_seguro,
        'arquivo_content_type': content_type,
    }


def _excluir_anexo_publicacao(caminho):
    if not caminho:
        return
    try:
        storage_excluir_arquivo(caminho)
    except SupabaseStorageError:
        logger.exception('Não foi possível remover um anexo do mural no Supabase Storage.')


def _membro_pode_publicar(turma, usuario, tipo, esta_enviando_arquivo=False):
    if turma.proprietario_id == usuario.pk:
        return True
    if tipo == PublicacaoTurma.Tipo.AVISO and not turma.membros_podem_publicar_avisos:
        return False
    if esta_enviando_arquivo and not turma.membros_podem_anexar:
        return False
    return True


def _expirar_convites(queryset, agora=None):
    agora = agora or timezone.now()
    expirados = 0
    with transaction.atomic():
        expirando = queryset.filter(
            status=ConviteTurma.Status.PENDENTE,
            expira_em__lte=agora,
        ).select_for_update(of=('self',)).select_related('turma', 'convidado', 'enviado_por')
        for convite in expirando:
            convite.status = ConviteTurma.Status.EXPIRADO
            convite.save(update_fields=['status', 'atualizado_em'])
            _criar_notificacao(
                destinatario=convite.convidado,
                tipo=Notificacao.Tipo.CONVITE_EXPIRADO,
                titulo='Convite expirado',
                mensagem=f'O convite para a turma “{convite.turma.nome}” expirou.',
                turma=convite.turma,
                convite=convite,
                remetente=convite.enviado_por,
            )
            expirados += 1
    return expirados


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
def turmas_list(request):
    turmas = (
        Turma.objects
        .filter(curso=request.user.curso)
        .filter(
            Q(proprietario=request.user)
            | Q(
                participacoes__usuario=request.user,
                participacoes__status=ParticipacaoTurma.Status.ATIVA,
            )
        )
        .annotate(membros_ativos=Count(
            'participacoes',
            filter=Q(participacoes__status=ParticipacaoTurma.Status.ATIVA),
            distinct=True,
        ))
        .distinct()
        .order_by('-atualizada_em', 'nome')
    )
    return render(request, get_template(request.user, 'turmas_list'), {
        'turmas': turmas,
    })


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
def turma_form(request, pk=None):
    turma = _turma_do_usuario(pk, request.user) if pk is not None else None
    if turma is not None:
        _exigir_proprietario(turma, request.user)
        if turma.status == Turma.Status.ARQUIVADA:
            messages.error(request, 'Uma turma arquivada não pode ser editada.')
            return redirect('core:turma_detail', pk=turma.pk)

    form = TurmaForm(request.POST or None, instance=turma)
    if request.method == 'POST' and form.is_valid():
        codigo = form.cleaned_data['codigo']
        turmas_com_codigo = Turma.objects.filter(curso=request.user.curso, codigo=codigo)
        if turma is not None:
            turmas_com_codigo = turmas_com_codigo.exclude(pk=turma.pk)
        if codigo and turmas_com_codigo.exists():
            form.add_error('codigo', 'Este código já está sendo usado em outra turma.')
        else:
            with transaction.atomic():
                turma_salva = form.save(commit=False)
                if turma is None:
                    turma_salva.curso = request.user.curso
                    turma_salva.proprietario = request.user
                turma_salva.save()
                if turma is None:
                    ParticipacaoTurma.objects.create(
                        turma=turma_salva,
                        usuario=request.user,
                        papel=ParticipacaoTurma.Papel.PROPRIETARIO,
                        status=ParticipacaoTurma.Status.ATIVA,
                        adicionado_por=request.user,
                    )
            messages.success(
                request,
                'Turma criada com sucesso.' if turma is None else 'Turma atualizada com sucesso.',
            )
            return redirect('core:turma_detail', pk=turma_salva.pk)

    return render(request, get_template(request.user, 'turma_form'), {
        'form': form,
        'turma': turma,
    })


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
def turma_detail(request, pk):
    turma = _turma_do_usuario(pk, request.user)
    _exigir_membro_ativo(turma, request.user)
    participacoes = turma.participacoes.filter(
        status=ParticipacaoTurma.Status.ATIVA,
    ).select_related('usuario')
    respostas = ComentarioTurma.objects.select_related('autor').order_by('criada_em', 'pk')
    comentarios = (
        ComentarioTurma.objects.filter(resposta_a__isnull=True)
        .select_related('autor')
        .prefetch_related(Prefetch('respostas', queryset=respostas))
        .order_by('criada_em', 'pk')
    )
    publicacoes = PublicacaoTurma.objects.filter(turma=turma).select_related(
        'autor',
    ).annotate(total_comentarios=Count('comentarios')).prefetch_related(
        Prefetch('comentarios', queryset=comentarios),
    )
    tipo = request.GET.get('tipo', '').strip()
    tipos_validos = {value for value, _label in PublicacaoTurma.Tipo.choices}
    if tipo in tipos_validos:
        publicacoes = publicacoes.filter(tipo=tipo)
    else:
        tipo = ''
    busca = request.GET.get('busca', '').strip()[:100]
    if busca:
        publicacoes = publicacoes.filter(
            Q(titulo__icontains=busca)
            | Q(conteudo__icontains=busca)
            | Q(autor__nome__icontains=busca)
        )
    publicacoes_paginadas = Paginator(publicacoes, 20).get_page(request.GET.get('pagina'))
    return render(request, get_template(request.user, 'turma_detail'), {
        'turma': turma,
        'participacoes': participacoes,
        'e_proprietario': turma.proprietario_id == request.user.pk,
        'publicacoes': publicacoes_paginadas,
        'publicacao_form': PublicacaoTurmaForm(),
        'tipos_publicacao': PublicacaoTurma.Tipo.choices,
        'filtro_tipo': tipo,
        'busca_publicacoes': busca,
    })


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
@require_POST
def turma_publicacao_criar(request, pk):
    turma = _turma_do_usuario(pk, request.user)
    _exigir_membro_ativo(turma, request.user)
    form = PublicacaoTurmaForm(request.POST, request.FILES)
    if turma.status != Turma.Status.ATIVA:
        messages.error(request, 'O mural está em modo de consulta porque a turma foi arquivada.')
    elif form.is_valid():
        if not _membro_pode_publicar(
            turma,
            request.user,
            form.cleaned_data['tipo'],
            esta_enviando_arquivo=bool(form.cleaned_data.get('arquivo')),
        ):
            messages.error(request, 'A configuração desta turma não permite essa publicação para membros.')
            return redirect('core:turma_detail', pk=turma.pk)
        dados_arquivo = {}
        arquivo = form.cleaned_data.get('arquivo')
        try:
            if arquivo:
                dados_arquivo = _enviar_anexo_publicacao(turma, arquivo)
        except SupabaseStorageError:
            logger.exception('Falha ao enviar anexo do mural para o Supabase Storage.')
            messages.error(request, 'Não foi possível armazenar o anexo. Verifique a configuração do bucket e tente novamente.')
            return redirect('core:turma_detail', pk=turma.pk)
        try:
            with transaction.atomic():
                publicacao = form.save(commit=False)
                publicacao.turma = turma
                publicacao.autor = request.user
                for campo, valor in dados_arquivo.items():
                    setattr(publicacao, campo, valor)
                publicacao.save()
                membros = ParticipacaoTurma.objects.filter(
                    turma=turma,
                    status=ParticipacaoTurma.Status.ATIVA,
                ).exclude(usuario=request.user).select_related('usuario')
                tipo_publicacao = publicacao.get_tipo_display().lower()
                titulo_notificacao = (
                    'Novo aviso na turma'
                    if publicacao.tipo == PublicacaoTurma.Tipo.AVISO
                    else 'Nova publicação na turma'
                )
                descricao_publicacao = publicacao.titulo or tipo_publicacao
                for participacao in membros:
                    _criar_notificacao(
                        destinatario=participacao.usuario,
                        tipo=Notificacao.Tipo.MURAL_INTERACAO,
                        titulo=titulo_notificacao,
                        mensagem=(
                            f'{request.user.nome} publicou {tipo_publicacao} '
                            f'“{descricao_publicacao}” na turma “{turma.nome}”.'
                        ),
                        turma=turma,
                        remetente=request.user,
                        publicacao=publicacao,
                    )
                _atualizar_atividade_turma(turma)
        except Exception:
            if dados_arquivo:
                _excluir_anexo_publicacao(dados_arquivo['arquivo_path'])
            raise
        messages.success(request, 'Publicação adicionada ao mural.')
    else:
        erros = '; '.join(
            f'{campo}: {", ".join(str(erro) for erro in lista)}'
            for campo, lista in form.errors.items()
        )
        messages.error(request, f'Revise os dados da publicação. {erros}')
    return redirect('core:turma_detail', pk=turma.pk)


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
@require_POST
def turma_publicacao_editar(request, pk, publicacao_pk):
    turma = _turma_do_usuario(pk, request.user)
    _exigir_membro_ativo(turma, request.user)
    publicacao = get_object_or_404(PublicacaoTurma, pk=publicacao_pk, turma=turma)
    if turma.status != Turma.Status.ATIVA:
        messages.error(request, 'O mural está em modo de consulta porque a turma foi arquivada.')
    elif publicacao.autor_id != request.user.pk and turma.proprietario_id != request.user.pk:
        raise PermissionDenied('Somente o autor ou o proprietário pode editar esta publicação.')
    else:
        form = PublicacaoTurmaForm(request.POST, request.FILES, instance=publicacao)
        if form.is_valid():
            arquivo = form.cleaned_data.get('arquivo')
            if not _membro_pode_publicar(
                turma,
                request.user,
                form.cleaned_data['tipo'],
                esta_enviando_arquivo=bool(arquivo),
            ):
                messages.error(request, 'A configuração desta turma não permite essa publicação para membros.')
                return redirect('core:turma_detail', pk=turma.pk)
            caminho_antigo = publicacao.arquivo_path
            dados_arquivo = {}
            try:
                if arquivo:
                    dados_arquivo = _enviar_anexo_publicacao(turma, arquivo)
                publicacao = form.save(commit=False)
                for campo, valor in dados_arquivo.items():
                    setattr(publicacao, campo, valor)
                publicacao.save()
            except SupabaseStorageError:
                logger.exception('Falha ao substituir anexo do mural no Supabase Storage.')
                messages.error(request, 'Não foi possível armazenar o anexo. Verifique a configuração do bucket e tente novamente.')
                return redirect('core:turma_detail', pk=turma.pk)
            except Exception:
                if dados_arquivo:
                    _excluir_anexo_publicacao(dados_arquivo['arquivo_path'])
                raise
            _atualizar_atividade_turma(turma)
            if dados_arquivo and caminho_antigo and caminho_antigo != publicacao.arquivo_path:
                _excluir_anexo_publicacao(caminho_antigo)
            messages.success(request, 'Publicação atualizada.')
        else:
            erros = '; '.join(
                f'{campo}: {", ".join(str(erro) for erro in lista)}'
                for campo, lista in form.errors.items()
            )
            messages.error(request, f'Revise os dados da publicação. {erros}')
    return redirect('core:turma_detail', pk=turma.pk)


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
@require_POST
def turma_publicacao_excluir(request, pk, publicacao_pk):
    turma = _turma_do_usuario(pk, request.user)
    _exigir_membro_ativo(turma, request.user)
    publicacao = get_object_or_404(PublicacaoTurma, pk=publicacao_pk, turma=turma)
    if turma.status != Turma.Status.ATIVA:
        messages.error(request, 'O mural está em modo de consulta porque a turma foi arquivada.')
    elif publicacao.autor_id != request.user.pk and turma.proprietario_id != request.user.pk:
        raise PermissionDenied('Somente o autor ou o proprietário pode remover esta publicação.')
    else:
        caminho_arquivo = publicacao.arquivo_path
        publicacao.delete()
        _excluir_anexo_publicacao(caminho_arquivo)
        _atualizar_atividade_turma(turma)
        messages.success(request, 'Publicação removida do mural.')
    return redirect('core:turma_detail', pk=turma.pk)


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
@require_POST
def turma_publicacao_fixar(request, pk, publicacao_pk):
    turma = _turma_do_usuario(pk, request.user)
    _exigir_proprietario(turma, request.user)
    publicacao = get_object_or_404(PublicacaoTurma, pk=publicacao_pk, turma=turma)
    if turma.status != Turma.Status.ATIVA:
        messages.error(request, 'Uma turma arquivada permite somente consulta.')
    else:
        publicacao.fixada = not publicacao.fixada
        publicacao.save(update_fields=['fixada', 'atualizada_em'])
        _atualizar_atividade_turma(turma)
        messages.success(
            request,
            'Publicação fixada.' if publicacao.fixada else 'Publicação desafixada.',
        )
    return redirect('core:turma_detail', pk=turma.pk)


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
@require_POST
def turma_comentario_criar(request, pk, publicacao_pk):
    turma = _turma_do_usuario(pk, request.user)
    _exigir_membro_ativo(turma, request.user)
    publicacao = get_object_or_404(PublicacaoTurma, pk=publicacao_pk, turma=turma)
    if turma.status != Turma.Status.ATIVA:
        messages.error(request, 'O mural está em modo de consulta porque a turma foi arquivada.')
        return redirect('core:turma_detail', pk=turma.pk)
    form = ComentarioTurmaForm(request.POST)
    resposta_id = request.POST.get('resposta_a', '').strip()
    resposta_a = None
    if resposta_id:
        resposta_a = get_object_or_404(
            ComentarioTurma,
            pk=resposta_id,
            publicacao=publicacao,
        )
        if resposta_a.resposta_a_id:
            resposta_a = resposta_a.resposta_a
    if not form.is_valid():
        messages.error(request, 'Escreva um comentário de até 3.000 caracteres.')
        return redirect(f'{reverse("core:turma_detail", args=[turma.pk])}#publicacao-{publicacao.pk}')

    with transaction.atomic():
        comentario = form.save(commit=False)
        comentario.publicacao = publicacao
        comentario.autor = request.user
        comentario.resposta_a = resposta_a
        comentario.save()
        destinatarios = set()
        if resposta_a and resposta_a.autor_id != request.user.pk:
            destinatarios.add(resposta_a.autor_id)
        if publicacao.autor_id != request.user.pk:
            destinatarios.add(publicacao.autor_id)
        por_id = User.objects.in_bulk(destinatarios)
        tipo = (
            Notificacao.Tipo.MURAL_INTERACAO
        )
        for destinatario_id in destinatarios:
            destinatario = por_id.get(destinatario_id)
            if destinatario is None:
                continue
            _criar_notificacao(
                destinatario=destinatario,
                tipo=tipo,
                titulo='Nova interação no mural',
                mensagem=f'{request.user.nome} comentou em “{publicacao.titulo or publicacao.get_tipo_display()}” na turma “{turma.nome}”.',
                turma=turma,
                remetente=request.user,
                publicacao=publicacao,
                comentario=comentario,
            )
        _atualizar_atividade_turma(turma)
    messages.success(request, 'Comentário adicionado.')
    return redirect(f'{reverse("core:turma_detail", args=[turma.pk])}#comentario-{comentario.pk}')


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
@require_POST
def turma_comentario_editar(request, pk, comentario_pk):
    turma = _turma_do_usuario(pk, request.user)
    _exigir_membro_ativo(turma, request.user)
    comentario = get_object_or_404(
        ComentarioTurma.objects.select_related('publicacao'),
        pk=comentario_pk,
        publicacao__turma=turma,
    )
    if turma.status != Turma.Status.ATIVA:
        messages.error(request, 'O mural está em modo de consulta porque a turma foi arquivada.')
    elif comentario.autor_id != request.user.pk and turma.proprietario_id != request.user.pk:
        raise PermissionDenied('Somente o autor ou o proprietário pode editar este comentário.')
    else:
        form = ComentarioTurmaForm(request.POST, instance=comentario)
        if form.is_valid():
            form.save()
            messages.success(request, 'Comentário atualizado.')
        else:
            messages.error(request, 'Revise o comentário e tente novamente.')
    return redirect(f'{reverse("core:turma_detail", args=[turma.pk])}#comentario-{comentario.pk}')


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
@require_POST
def turma_comentario_excluir(request, pk, comentario_pk):
    turma = _turma_do_usuario(pk, request.user)
    _exigir_membro_ativo(turma, request.user)
    comentario = get_object_or_404(
        ComentarioTurma.objects.select_related('publicacao'),
        pk=comentario_pk,
        publicacao__turma=turma,
    )
    publicacao_pk = comentario.publicacao_id
    if turma.status != Turma.Status.ATIVA:
        messages.error(request, 'O mural está em modo de consulta porque a turma foi arquivada.')
    elif comentario.autor_id != request.user.pk and turma.proprietario_id != request.user.pk:
        raise PermissionDenied('Somente o autor ou o proprietário pode remover este comentário.')
    else:
        comentario.delete()
        messages.success(request, 'Comentário removido.')
    return redirect(f'{reverse("core:turma_detail", args=[turma.pk])}#publicacao-{publicacao_pk}')


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
@require_GET
def turma_arquivo_baixar(request, pk, publicacao_pk):
    turma = _turma_do_usuario(pk, request.user)
    _exigir_membro_ativo(turma, request.user)
    publicacao = get_object_or_404(
        PublicacaoTurma,
        pk=publicacao_pk,
        turma=turma,
    )
    if not publicacao.arquivo_path:
        raise PermissionDenied('Esta publicação não possui arquivo anexado.')
    try:
        conteudo = storage_baixar_arquivo(publicacao.arquivo_path)
    except SupabaseStorageError:
        logger.exception('Falha ao baixar anexo privado do mural.')
        messages.error(request, 'Não foi possível baixar o anexo. Tente novamente mais tarde.')
        return redirect('core:turma_detail', pk=turma.pk)

    nome = get_valid_filename(Path(publicacao.arquivo_nome).name) or 'material-academico'
    resposta = HttpResponse(
        conteudo,
        content_type=publicacao.arquivo_content_type or 'application/octet-stream',
    )
    resposta['Content-Disposition'] = f'attachment; filename="{nome}"'
    resposta['X-Content-Type-Options'] = 'nosniff'
    resposta['Cache-Control'] = 'private, no-store'
    return resposta


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
def turma_membros(request, pk):
    turma = _turma_do_usuario(pk, request.user)
    _exigir_proprietario(turma, request.user)
    _expirar_convites(turma.convites.all())

    busca_form = BuscaUsuarioTurmaForm(request.GET or None)
    resultados = []
    termo = ''
    if busca_form.is_valid():
        termo = busca_form.cleaned_data['busca'].strip()
    if len(termo) >= 2:
        usuarios = list(
            User.objects.filter(
                curso=turma.curso,
                is_active=True,
            )
            .exclude(pk=request.user.pk)
            .filter(Q(nome__icontains=termo) | Q(email__icontains=termo))
            .only('pk', 'nome', 'email')
            .order_by('nome')[:25]
        )
        ids = [usuario.pk for usuario in usuarios]
        participacoes_por_usuario = {
            participacao.usuario_id: participacao
            for participacao in turma.participacoes.filter(usuario_id__in=ids)
        }
        convites_por_usuario = {}
        for convite in turma.convites.filter(convidado_id__in=ids).order_by('-enviado_em'):
            convites_por_usuario.setdefault(convite.convidado_id, convite)

        for usuario in usuarios:
            participacao = participacoes_por_usuario.get(usuario.pk)
            convite = convites_por_usuario.get(usuario.pk)
            if participacao and participacao.status == ParticipacaoTurma.Status.ATIVA:
                estado, rotulo = 'membro', 'Já é membro'
            elif convite and convite.status == ConviteTurma.Status.PENDENTE:
                estado, rotulo = 'pendente', 'Convite pendente'
            elif participacao and participacao.status == ParticipacaoTurma.Status.REMOVIDA:
                estado, rotulo = 'removida', 'Removido anteriormente'
            elif participacao and participacao.status == ParticipacaoTurma.Status.SAIU:
                estado, rotulo = 'saiu', 'Saiu anteriormente'
            elif convite:
                estado, rotulo = convite.status, convite.get_status_display()
            else:
                estado, rotulo = 'disponivel', 'Pode convidar'
            resultados.append({
                'usuario': usuario,
                'estado': estado,
                'estado_rotulo': rotulo,
                'pode_convidar': (
                    turma.status == Turma.Status.ATIVA
                    and estado not in {'membro', 'pendente'}
                ),
            })

    return render(request, get_template(request.user, 'turma_membros'), {
        'turma': turma,
        'participacoes': turma.participacoes.filter(
            status=ParticipacaoTurma.Status.ATIVA,
        ).select_related('usuario'),
        'busca_form': busca_form,
        'resultados_busca': resultados,
        'termo_busca': termo,
        'convites': turma.convites.select_related('convidado').order_by('-enviado_em')[:50],
    })


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
@require_GET
def turma_buscar_usuarios(request, pk):
    turma = _turma_do_usuario(pk, request.user)
    _exigir_proprietario(turma, request.user)
    form = BuscaUsuarioTurmaForm(request.GET)
    if not form.is_valid():
        return JsonResponse({'ok': False, 'errors': form.errors}, status=400)

    termo = form.cleaned_data['busca'].strip()
    if len(termo) < 2:
        return JsonResponse({'ok': True, 'resultados': []})

    usuarios = list(
        User.objects.filter(curso=turma.curso, is_active=True)
        .exclude(pk=request.user.pk)
        .filter(Q(nome__icontains=termo) | Q(email__icontains=termo))
        .only('pk', 'nome')
        .order_by('nome', 'pk')[:25]
    )
    ids = [usuario.pk for usuario in usuarios]
    participacoes = {
        participacao.usuario_id: participacao
        for participacao in turma.participacoes.filter(usuario_id__in=ids)
    }
    convite_recente = ConviteTurma.objects.filter(
        turma=turma,
        convidado_id=OuterRef('convidado_id'),
    ).order_by('-enviado_em').values('pk')[:1]
    convites = {
        convite.convidado_id: convite
        for convite in ConviteTurma.objects.filter(
            turma=turma,
            convidado_id__in=ids,
        ).annotate(convite_recente_id=Subquery(convite_recente))
        .filter(pk=F('convite_recente_id'))
    }

    resultados = []
    for usuario in usuarios:
        participacao = participacoes.get(usuario.pk)
        convite = convites.get(usuario.pk)
        if participacao and participacao.status == ParticipacaoTurma.Status.ATIVA:
            estado, rotulo = 'membro', 'Já é membro'
        elif convite and convite.status == ConviteTurma.Status.PENDENTE:
            estado, rotulo = 'pendente', 'Convite pendente'
        elif participacao and participacao.status == ParticipacaoTurma.Status.REMOVIDA:
            estado, rotulo = 'removida', 'Removido anteriormente'
        elif participacao and participacao.status == ParticipacaoTurma.Status.SAIU:
            estado, rotulo = 'saiu', 'Saiu anteriormente'
        elif convite:
            estado, rotulo = convite.status, convite.get_status_display()
        else:
            estado, rotulo = 'disponivel', 'Disponível para convite'
        resultados.append({
            'id': usuario.pk,
            'nome': usuario.nome,
            'status_conta': 'ativa',
            'estado': estado,
            'estado_rotulo': rotulo,
            'pode_convidar': (
                turma.status == Turma.Status.ATIVA
                and estado not in {'membro', 'pendente'}
            ),
        })

    return JsonResponse({'ok': True, 'resultados': resultados})


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
@require_POST
def turma_convidar(request, pk):
    turma = _turma_do_usuario(pk, request.user)
    _exigir_proprietario(turma, request.user)
    form = EnviarConviteTurmaForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Não foi possível validar os dados do convite.')
        return redirect('core:turma_membros', pk=turma.pk)

    convidado = get_object_or_404(
        User,
        pk=form.cleaned_data['convidado_id'],
        curso=turma.curso,
        is_active=True,
    )
    if convidado.pk == request.user.pk:
        messages.error(request, 'Você já é o proprietário desta turma.')
        return redirect('core:turma_membros', pk=turma.pk)

    agora = timezone.now()
    try:
        with transaction.atomic():
            turma = Turma.objects.select_for_update().get(pk=turma.pk)
            if turma.status != Turma.Status.ATIVA:
                messages.error(request, 'Não é possível convidar pessoas para uma turma arquivada.')
                return redirect('core:turma_membros', pk=turma.pk)
            _expirar_convites(
                ConviteTurma.objects.filter(turma=turma, convidado=convidado),
                agora=agora,
            )
            if turma.participacoes.filter(
                usuario=convidado,
                status=ParticipacaoTurma.Status.ATIVA,
            ).exists():
                messages.error(request, 'Este usuário já participa da turma.')
                return redirect('core:turma_membros', pk=turma.pk)
            convite = ConviteTurma.objects.create(
                turma=turma,
                convidado=convidado,
                enviado_por=request.user,
                mensagem=form.cleaned_data['mensagem'],
                enviado_em=agora,
                expira_em=agora + timedelta(days=ConviteTurma.DIAS_PARA_EXPIRAR),
            )
            _criar_notificacao(
                destinatario=convidado,
                tipo=Notificacao.Tipo.CONVITE,
                titulo='Novo convite para uma turma',
                mensagem=f'{request.user.nome} convidou você para participar da turma “{turma.nome}”.',
                turma=turma,
                convite=convite,
                remetente=request.user,
            )
            _atualizar_atividade_turma(turma)
    except IntegrityError:
        messages.error(request, 'Este usuário já possui um convite pendente para a turma.')
    else:
        messages.success(request, f'Convite enviado para {convidado.nome}.')
    return redirect('core:turma_membros', pk=turma.pk)


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
def convites_turmas(request):
    _expirar_convites(ConviteTurma.objects.filter(convidado=request.user))
    convites = (
        ConviteTurma.objects
        .filter(convidado=request.user, turma__curso=request.user.curso)
        .select_related('turma', 'enviado_por')
        .order_by('-enviado_em')
    )
    return render(request, get_template(request.user, 'convites_turmas'), {
        'convites_pendentes': convites.filter(status=ConviteTurma.Status.PENDENTE),
        'convites_historico': convites.exclude(status=ConviteTurma.Status.PENDENTE)[:100],
    })


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
@require_POST
def convite_responder(request, pk, resposta):
    if resposta not in {'aceitar', 'recusar'}:
        raise PermissionDenied
    agora = timezone.now()
    with transaction.atomic():
        convite_inicial = get_object_or_404(
            ConviteTurma.objects.only('turma_id'),
            pk=pk,
            convidado=request.user,
            turma__curso=request.user.curso,
        )
        turma = get_object_or_404(
            Turma.objects.select_for_update(),
            pk=convite_inicial.turma_id,
            curso=request.user.curso,
        )
        convite = get_object_or_404(
            ConviteTurma.objects.select_for_update().select_related('enviado_por'),
            pk=pk,
            convidado=request.user,
            turma=turma,
        )
        if (
            convite.status == ConviteTurma.Status.PENDENTE
            and convite.expira_em is not None
            and agora >= convite.expira_em
        ):
            _expirar_convites(
                ConviteTurma.objects.filter(pk=convite.pk),
                agora=agora,
            )
            messages.error(request, 'Este convite expirou e não pode mais ser respondido.')
            return redirect('core:convites_turmas')
        if convite.status != ConviteTurma.Status.PENDENTE:
            messages.error(request, 'Este convite já foi respondido ou não está mais disponível.')
            return redirect('core:convites_turmas')
        if turma.status != Turma.Status.ATIVA:
            convite.status = ConviteTurma.Status.CANCELADO
            convite.cancelado_em = agora
            convite.save(update_fields=['status', 'cancelado_em', 'atualizado_em'])
            messages.error(request, 'A turma foi arquivada; o convite não está mais disponível.')
            return redirect('core:convites_turmas')

        if resposta == 'aceitar':
            participacao, criada = ParticipacaoTurma.objects.get_or_create(
                turma=convite.turma,
                usuario=request.user,
                defaults={
                    'papel': ParticipacaoTurma.Papel.MEMBRO,
                    'status': ParticipacaoTurma.Status.ATIVA,
                    'adicionado_por': convite.enviado_por,
                    'entrou_em': agora,
                },
            )
            if not criada:
                participacao.papel = ParticipacaoTurma.Papel.MEMBRO
                participacao.status = ParticipacaoTurma.Status.ATIVA
                participacao.adicionado_por = convite.enviado_por
                participacao.entrou_em = agora
                participacao.saiu_em = None
                participacao.save(update_fields=[
                    'papel', 'status', 'adicionado_por', 'entrou_em', 'saiu_em', 'atualizada_em',
                ])
            convite.status = ConviteTurma.Status.ACEITO
            tipo_notificacao = Notificacao.Tipo.CONVITE_ACEITO
            titulo = 'Convite aceito'
            mensagem = f'{request.user.nome} aceitou o convite para a turma “{turma.nome}”.'
        else:
            convite.status = ConviteTurma.Status.RECUSADO
            tipo_notificacao = Notificacao.Tipo.CONVITE_RECUSADO
            titulo = 'Convite recusado'
            mensagem = f'{request.user.nome} recusou o convite para a turma “{turma.nome}”.'

        convite.respondido_em = agora
        convite.save(update_fields=['status', 'respondido_em', 'atualizado_em'])
        _criar_notificacao(
            destinatario=convite.enviado_por,
            tipo=tipo_notificacao,
            titulo=titulo,
            mensagem=mensagem,
            turma=turma,
            convite=convite,
            remetente=request.user,
        )
        _atualizar_atividade_turma(turma)

    messages.success(
        request,
        'Você entrou na turma.' if resposta == 'aceitar' else 'Convite recusado.',
    )
    if resposta == 'aceitar':
        return redirect('core:turma_detail', pk=convite.turma_id)
    return redirect('core:convites_turmas')


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
@require_POST
def convite_cancelar(request, pk, convite_pk):
    turma = _turma_do_usuario(pk, request.user)
    _exigir_proprietario(turma, request.user)
    with transaction.atomic():
        turma = Turma.objects.select_for_update().get(pk=turma.pk)
        _expirar_convites(turma.convites.all())
        convite = get_object_or_404(
            ConviteTurma.objects.select_for_update(),
            pk=convite_pk,
            turma=turma,
        )
        if convite.status != ConviteTurma.Status.PENDENTE:
            messages.error(request, 'Somente convites pendentes podem ser cancelados.')
            return redirect('core:turma_membros', pk=turma.pk)
        convite.status = ConviteTurma.Status.CANCELADO
        convite.cancelado_em = timezone.now()
        convite.save(update_fields=['status', 'cancelado_em', 'atualizado_em'])
        _criar_notificacao(
            destinatario=convite.convidado,
            tipo=Notificacao.Tipo.CONVITE_CANCELADO,
            titulo='Convite cancelado',
            mensagem=f'O convite para a turma “{turma.nome}” foi cancelado.',
            turma=turma,
            convite=convite,
            remetente=request.user,
        )
        _atualizar_atividade_turma(turma)
    messages.success(request, 'Convite cancelado.')
    return redirect('core:turma_membros', pk=turma.pk)


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
@require_POST
def turma_membro_remover(request, pk, participacao_pk):
    turma = _turma_do_usuario(pk, request.user)
    _exigir_proprietario(turma, request.user)
    if turma.status != Turma.Status.ATIVA:
        messages.error(request, 'A turma arquivada não aceita alterações de membros.')
        return redirect('core:turma_detail', pk=turma.pk)
    with transaction.atomic():
        turma = Turma.objects.select_for_update().get(pk=turma.pk)
        if turma.status != Turma.Status.ATIVA:
            messages.error(request, 'A turma arquivada não aceita alterações de membros.')
            return redirect('core:turma_detail', pk=turma.pk)
        participacao = get_object_or_404(
            ParticipacaoTurma.objects.select_for_update().select_related('usuario'),
            pk=participacao_pk,
            turma=turma,
            status=ParticipacaoTurma.Status.ATIVA,
        )
        if participacao.papel == ParticipacaoTurma.Papel.PROPRIETARIO:
            raise PermissionDenied('O proprietário não pode ser removido da própria turma.')
        participacao.status = ParticipacaoTurma.Status.REMOVIDA
        participacao.saiu_em = timezone.now()
        participacao.save(update_fields=['status', 'saiu_em', 'atualizada_em'])
        _criar_notificacao(
            destinatario=participacao.usuario,
            tipo=Notificacao.Tipo.MEMBRO_REMOVIDO,
            titulo='Acesso à turma removido',
            mensagem=f'Você foi removido da turma “{turma.nome}”.',
            turma=turma,
            remetente=request.user,
        )
        _atualizar_atividade_turma(turma)
    messages.success(request, f'{participacao.usuario.nome} foi removido da turma.')
    return redirect('core:turma_membros', pk=turma.pk)


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
@require_POST
def turma_sair(request, pk):
    turma = _turma_do_usuario(pk, request.user)
    if turma.proprietario_id == request.user.pk:
        messages.error(request, 'O proprietário precisa arquivar a turma antes de sair.')
        return redirect('core:turma_detail', pk=turma.pk)
    with transaction.atomic():
        turma = Turma.objects.select_for_update().get(pk=turma.pk)
        participacao = get_object_or_404(
            ParticipacaoTurma.objects.select_for_update(),
            turma=turma,
            usuario=request.user,
            status=ParticipacaoTurma.Status.ATIVA,
        )
        participacao.status = ParticipacaoTurma.Status.SAIU
        participacao.saiu_em = timezone.now()
        participacao.save(update_fields=['status', 'saiu_em', 'atualizada_em'])
        _criar_notificacao(
            destinatario=turma.proprietario,
            tipo=Notificacao.Tipo.MEMBRO_SAIU,
            titulo='Membro saiu da turma',
            mensagem=f'{request.user.nome} saiu da turma “{turma.nome}”.',
            turma=turma,
            remetente=request.user,
        )
        _atualizar_atividade_turma(turma)
    messages.success(request, 'Você saiu da turma.')
    return redirect('core:turmas_list')


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
@require_POST
def turma_arquivar(request, pk):
    turma = _turma_do_usuario(pk, request.user)
    _exigir_proprietario(turma, request.user)
    if turma.status == Turma.Status.ARQUIVADA:
        messages.info(request, 'Esta turma já está arquivada.')
        return redirect('core:turma_detail', pk=turma.pk)
    agora = timezone.now()
    with transaction.atomic():
        turma = Turma.objects.select_for_update().get(pk=turma.pk)
        if turma.status == Turma.Status.ARQUIVADA:
            messages.info(request, 'Esta turma já está arquivada.')
            return redirect('core:turma_detail', pk=turma.pk)
        turma.status = Turma.Status.ARQUIVADA
        turma.save(update_fields=['status', 'atualizada_em'])
        _expirar_convites(
            turma.convites.filter(status=ConviteTurma.Status.PENDENTE),
            agora=agora,
        )
        pendentes = turma.convites.filter(status=ConviteTurma.Status.PENDENTE)
        for convite in pendentes.select_related('convidado'):
            convite.status = ConviteTurma.Status.CANCELADO
            convite.cancelado_em = agora
            convite.save(update_fields=['status', 'cancelado_em', 'atualizado_em'])
            _criar_notificacao(
                destinatario=convite.convidado,
                tipo=Notificacao.Tipo.CONVITE_CANCELADO,
                titulo='Convite cancelado',
                mensagem=f'A turma “{turma.nome}” foi arquivada e o convite foi cancelado.',
                turma=turma,
                convite=convite,
                remetente=request.user,
            )
    messages.success(request, 'Turma arquivada. O conteúdo permanece disponível para consulta.')
    return redirect('core:turma_detail', pk=turma.pk)


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
def notificacoes_turmas(request):
    notificacoes = Notificacao.objects.filter(destinatario=request.user).select_related(
        'turma', 'convite', 'remetente',
    )[:100]
    return render(request, get_template(request.user, 'notificacoes_turmas'), {
        'notificacoes': notificacoes,
        'notificacoes_nao_lidas': Notificacao.objects.filter(
            destinatario=request.user,
            lida=False,
        ).count(),
    })


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
@require_GET
def notificacoes_contagem(request):
    quantidade = Notificacao.objects.filter(
        destinatario=request.user,
        lida=False,
    ).count()
    return JsonResponse({'ok': True, 'nao_lidas': quantidade})


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
@require_POST
def notificacao_abrir(request, pk):
    notificacao = get_object_or_404(
        Notificacao.objects.select_related('turma', 'publicacao'),
        pk=pk,
        destinatario=request.user,
    )
    if not notificacao.lida:
        notificacao.lida = True
        notificacao.lida_em = timezone.now()
        notificacao.save(update_fields=['lida', 'lida_em'])

    if notificacao.tipo == Notificacao.Tipo.CONVITE:
        return redirect('core:convites_turmas')
    if notificacao.tipo in {
        Notificacao.Tipo.CONVITE_CANCELADO,
        Notificacao.Tipo.CONVITE_EXPIRADO,
    }:
        return redirect('core:convites_turmas')
    turma = notificacao.turma
    if notificacao.publicacao_id and turma:
        publicacao = notificacao.publicacao
        anteriores = PublicacaoTurma.objects.filter(turma=turma).filter(
            Q(fixada__gt=publicacao.fixada)
            | Q(fixada=publicacao.fixada, criada_em__gt=publicacao.criada_em)
            | Q(
                fixada=publicacao.fixada,
                criada_em=publicacao.criada_em,
                pk__gt=publicacao.pk,
            )
        ).count()
        pagina = anteriores // 20 + 1
        return redirect(
            f'{reverse("core:turma_detail", args=[turma.pk])}?pagina={pagina}'
            f'#publicacao-{notificacao.publicacao_id}'
        )
    if turma and turma.curso_id == request.user.curso_id:
        if turma.proprietario_id == request.user.pk:
            return redirect('core:turma_membros', pk=turma.pk)
        if turma.participacoes.filter(
            usuario=request.user,
            status=ParticipacaoTurma.Status.ATIVA,
        ).exists():
            return redirect('core:turma_detail', pk=turma.pk)
    return redirect('core:notificacoes_turmas')


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
@require_POST
def notificacao_marcar_lida(request, pk):
    notificacao = get_object_or_404(Notificacao, pk=pk, destinatario=request.user)
    if not notificacao.lida:
        notificacao.lida = True
        notificacao.lida_em = timezone.now()
        notificacao.save(update_fields=['lida', 'lida_em'])
    return redirect('core:notificacoes_turmas')


@login_required
@areas_obrigatorias('agro', 'admin', 'contabeis')
@require_POST
def notificacoes_marcar_todas_lidas(request):
    atualizadas = Notificacao.objects.filter(
        destinatario=request.user,
        lida=False,
    ).update(lida=True, lida_em=timezone.now())
    if 'application/json' in request.headers.get('Accept', ''):
        return JsonResponse({
            'ok': True,
            'marcadas': atualizadas,
            'nao_lidas': 0,
        })
    messages.success(request, 'Notificações marcadas como lidas.')
    return redirect('core:notificacoes_turmas')

@autenticacao_obrigatoria()
def dashboard(request):
    curso = request.user.curso

    if curso is None:
        return render(request, 'index.html')

    destino = {
        'contabeis': 'contabeis:dashboard',
        'agro': 'agronomico:dashboard',
        'admin': 'administraco:admindash',
    }.get(curso.slug)

    if destino is None:
        # slug não mapeado — cai num dashboard genérico do core em vez de quebrar
        return render(request, 'index.html', {'curso': curso})

    return redirect(destino)


# Atividades ---- CRUD e LIST

@login_required
def atividades_list(request):
    atividades = Atividade.objects.filter(usuario=request.user).select_related('disciplina')

    for atividade in atividades:
        atividade.sincronizar_status_atraso()

    context ={
        'atividades':atividades,
    }   
    return render(request, get_template(request.user, 'atividades_list'), context)


@login_required
def atividade_create(request):
    if request.method == 'POST':
        form = AtividadesForm(request.POST, usuario=request.user)
        if form.is_valid():
            atividade = form.save(commit=False)
            atividade.usuario = request.user
            atividade.save()
            return redirect('core:atividade_list')
    else:
        form = AtividadesForm(usuario=request.user)

    context = {
        'form': form,
    }
    return render(request, get_template(request.user, 'atividade_form'), context)


@login_required
def atividade_detail(request, pk):
    """
    Retorna os dados de uma atividade em JSON, pra preencher o modal
    de visualização/edição sem recarregar a página.
    """
    atividade = get_object_or_404(Atividade, pk=pk, usuario=request.user)

    prazo_local = timezone.localtime(atividade.prazo) if atividade.prazo else None

    data = {
        'id': atividade.pk,
        'titulo': atividade.titulo,
        'descricao': atividade.descricao,
        'disciplina_id': atividade.disciplina_id,
        'tipo': atividade.tipo,
        'prazo': prazo_local.strftime('%Y-%m-%dT%H:%M') if prazo_local else '',
        'prioridade': atividade.prioridade,
        'status': atividade.status,
        'observacoes': atividade.observacoes,
        'choices': {
            'tipo': list(Atividade.Tipo.choices),
            'prioridade': list(Atividade.Prioridade.choices),
            'status': list(Atividade.Status.choices),
        },
        'disciplinas': list(
            Disciplina.objects.filter(usuario=request.user).values('id', 'nome')
        ),
    }
    return JsonResponse(data)


@login_required
@require_POST
def atividade_update(request, pk):
    """
    Atualiza uma atividade existente (inclui a troca de status) via JSON,
    usado pelo formulário dentro do modal.
    """
    atividade = get_object_or_404(Atividade, pk=pk, usuario=request.user)
    form = AtividadesForm(request.POST, instance=atividade, usuario=request.user)

    if form.is_valid():
        atividade = form.save()
        prazo_local = timezone.localtime(atividade.prazo) if atividade.prazo else None
        return JsonResponse({
            'ok': True,
            'atividade': {
                'id': atividade.pk,
                'titulo': atividade.titulo,
                'disciplina_nome': atividade.disciplina.nome if atividade.disciplina else '',
                'prazo_exibicao': prazo_local.strftime('%d/%m/%Y %H:%M') if prazo_local else '',
                'status': atividade.status,
                'status_display': atividade.get_status_display(),
            },
        })

    return JsonResponse({'ok': False, 'errors': form.errors}, status=400)


@login_required
@require_POST
def atividade_finalizar(request, pk):
    """
    Finaliza uma atividade do usuário autenticado sem exigir o envio de
    todos os campos do formulário de edição.
    """
    atividade = get_object_or_404(Atividade, pk=pk, usuario=request.user)

    if atividade.status != Atividade.Status.CONCLUIDA:
        atividade.status = Atividade.Status.CONCLUIDA
        atividade.save(update_fields=['status'])

    return JsonResponse({
        'ok': True,
        'atividade': {
            'id': atividade.pk,
            'status': atividade.status,
            'status_display': atividade.get_status_display(),
        },
    })


@login_required
@require_POST
def atividade_alternar_conclusao(request, pk):
    atividade = get_object_or_404(Atividade, pk=pk, usuario=request.user)
    atividade.status = (
        Atividade.Status.PENDENTE
        if atividade.status == Atividade.Status.CONCLUIDA
        else Atividade.Status.CONCLUIDA
    )
    atividade.save(update_fields=['status'])

    atividades = Atividade.objects.filter(usuario=request.user)
    total = atividades.count()
    concluidas = atividades.filter(status=Atividade.Status.CONCLUIDA).count()
    return JsonResponse({
        'ok': True,
        'finalizada': atividade.status == Atividade.Status.CONCLUIDA,
        'concluidas': concluidas,
        'total': total,
        'percentual': round(concluidas * 100 / total) if total else 0,
    })


@login_required
@require_POST
def atividade_delete(request, pk):
    atividade = get_object_or_404(Atividade, pk=pk, usuario=request.user)
    atividade.delete()
    return JsonResponse({'ok': True})


@login_required
def projetos_list(request):
    projetos = (
        Projeto.objects
        .filter(responsavel=request.user)
        .distinct()
        .order_by('prazo')
    )
 
    context = {
        'projetos': projetos,
        'status_choices':Projeto.Status.choices,

    }
    return render(request, get_template(request.user, 'projetos_list'), context)


@login_required
def projeto_create(request):
    if request.method == 'POST':
        form = ProjetoForm(request.POST)
        
        if form.is_valid():
            projeto = form.save(commit=False)
            projeto.responsavel = request.user
            projeto.definir_progresso()
            projeto.save()
            return redirect('core:projeto_list')
    else:
        form = ProjetoForm()

    context = {
        'form': form,
    }
    return render(request, get_template(request.user, 'projeto_form'), context)


@login_required
@require_POST
def projeto_update(request, pk):
    projeto = get_object_or_404(Projeto, pk=pk)
    form = ProjetoForm(request.POST, instance=projeto)

    if not form.is_valid():
        return JsonResponse({
                'ok': False, "erros":form.errors})

    projeto = form.save(commit=False)
    projeto.definir_progresso()
    projeto.save()
    progresso = projeto.progresso

    return JsonResponse(
        {
            "ok": True,
            "projeto":{
                "id":projeto.id,
                "nome":projeto.nome,
                "feitos":projeto.feitos,
                "descricao":projeto.descricao,
                "status": projeto.status,
                "status_display": projeto.get_status_display(),
                "progresso":progresso,
            },
        }
    )


@login_required
@require_POST
def projeto_atualizar_progresso(request, pk):
    projeto = get_object_or_404(Projeto, pk=pk, responsavel=request.user)
    try:
        progresso = int(request.POST.get('progresso', ''))
    except (TypeError, ValueError):
        return JsonResponse({'ok': False, 'error': 'Informe um percentual válido.'}, status=400)

    if not 0 <= progresso <= 100:
        return JsonResponse({'ok': False, 'error': 'O progresso deve estar entre 0 e 100.'}, status=400)

    projeto.progresso = progresso
    projeto.save(update_fields=['progresso'])

    projetos_ativos = (
        Projeto.objects
        .filter(responsavel=request.user)
        .exclude(status=Projeto.Status.CONCLUIDO)
    )
    media_progresso = projetos_ativos.aggregate(media=Avg('progresso'))['media'] or 0
    return JsonResponse({
        'ok': True,
        'progresso': projeto.progresso,
        'media_progresso': round(media_progresso),
        'projetos_ativos': projetos_ativos.count(),
    })

@login_required
def painel_projeto(request):
    projeto = Projeto.objects.filter(responsavel=request.user)
    integrantes = ParticipacaoProjeto.objects.filter(projeto__in=projeto)
    context = {'projeto':projeto,
               'integrantes':integrantes}

    return render(request, get_template(request.user, 'projeto_painel'), context) 

@login_required
def projeto_add_integrante(request):
    form = ParticipacaoProjetoForm(request.POST, responsavel=request.user)

    if request.method == 'POST' and form.is_valid():
        form.save()
        return redirect('core:projeto_add_integrante')
    context = {
        'form':form
    }
    return render(request, get_template(request.user, 'projeto_integrante_form'), context)

@login_required
@require_POST
def projeto_delete_integrante(request, pk):
    integrante = get_object_or_404(
        ParticipacaoProjeto,
        pk=pk,
        projeto__responsavel=request.user,
    )
    integrante.delete()
    return JsonResponse({'ok' : True})


@login_required
@require_POST
def projeto_add_integrante_dashboard(request, pk):
    projeto = get_object_or_404(Projeto, pk=pk, responsavel=request.user)
    prefix = f'integrante-{projeto.pk}'
    form = ParticipacaoProjetoForm(
        request.POST,
        responsavel=request.user,
        prefix=prefix,
    )

    if form.is_valid() and form.cleaned_data['projeto'].pk == projeto.pk:
        integrante = form.save()
        iniciais = ''.join(
            parte[0] for parte in integrante.usuario.split()[:2] if parte
        ).upper()
        return JsonResponse({
            'ok': True,
            'integrante': {
                'id': integrante.pk,
                'nome': integrante.usuario,
                'iniciais': iniciais or integrante.usuario[:1].upper(),
                'tarefa': integrante.tarefa,
                'delete_url': reverse(
                    'core:projeto_delete_integrante',
                    kwargs={'pk': integrante.pk},
                ),
            },
        })

    if form.is_valid():
        form.add_error('projeto', 'Selecione o projeto correto para adicionar o integrante.')

    return JsonResponse({
        'ok': False,
        'errors': form.errors.get_json_data(),
    }, status=400)

    
@login_required
@require_POST
def projeto_delete(request, pk):
    projeto = get_object_or_404(Projeto, pk=pk)
    projeto.delete()
    return JsonResponse({'ok': True})

    


# Disciplinas ---- List e Create

@login_required
def disciplinas_list(request):
    disciplinas = Disciplina.objects.filter(usuario=request.user)

    context = {
        'disciplinas': disciplinas,
    }
    return render(request, get_template(request.user, 'disciplinas_list'), context)


@login_required
def disciplina_create(request):
    if request.method == 'POST':
        form = DisciplinaForm(request.POST)
        if form.is_valid():
            disciplina = form.save(commit=False)
            disciplina.usuario = request.user
            disciplina.save()
            return redirect('core:disciplina_list')
    else:
        form = DisciplinaForm()

    context = {
        'form': form,
    }
    return render(request, get_template(request.user, 'disciplina_form'), context)


@login_required
@require_POST
def disciplina_delete(request, pk):
    disciplina = get_object_or_404(Disciplina, pk=pk, usuario=request.user)
    disciplina.delete()

    return JsonResponse({'ok': True})


@login_required
@require_POST
def disciplina_update(request, pk):
    """
    Atualiza uma DISCIPLINA  existente (inclui a troca de status) via JSON,
    usado pelo formulário dentro do modal.
    """
    disciplina = get_object_or_404(Disciplina, pk=pk, usuario=request.user)
    form = DisciplinaForm(request.POST, instance=disciplina)

    if form.is_valid():
        disciplina = form.save()
        return JsonResponse({
            'ok': True,
            'disciplina': {
                'id': disciplina.pk,
                'nome': disciplina.nome,
                'semestre': disciplina.semestre,
                'professor':disciplina.professor,
                'descricao':disciplina.descricao,
            },
        })

    return JsonResponse({'ok': False, 'errors': form.errors}, status=400)

@login_required
def notas_amostragen(request):
    disciplinas = (
        Disciplina.objects
        .filter(usuario=request.user)
        .prefetch_related('disciplinas_notas')
    )
    disciplinas_notas = []

    for disciplina in disciplinas:
        avaliacoes = list(disciplina.disciplinas_notas.all())
        lancadas = [avaliacao for avaliacao in avaliacoes if avaliacao.nota is not None]
        pendentes = [avaliacao for avaliacao in avaliacoes if avaliacao.nota is None]

        peso_total = sum((avaliacao.peso for avaliacao in lancadas), Decimal('0'))
        if peso_total:
            media_atual = (
                sum(
                    (avaliacao.nota * avaliacao.peso for avaliacao in lancadas),
                    Decimal('0'),
                ) / peso_total
            ).quantize(Decimal('0.01'))
        else:
            media_atual = None

        nota_necessaria = disciplina.nota_necessaria
        if nota_necessaria is not None and nota_necessaria > Decimal('10'):
            situacao = 'Meta inviável'
        elif (
            media_atual is not None
            and nota_necessaria is not None
            and media_atual >= nota_necessaria
        ):
            situacao = 'Meta atingida'
        else:
            situacao = 'Em andamento'

        disciplinas_notas.append({
            'disciplina': disciplina,
            'avaliacoes': avaliacoes,
            'avaliacao_form': AvaliacaoForm(
                disciplina=disciplina,
                prefix=f'avaliacao-{disciplina.pk}',
            ),
            'media_atual': media_atual,
            'tem_media': media_atual is not None,
            'quantidade_lancadas': len(lancadas),
            'quantidade_pendentes': len(pendentes),
            'situacao': situacao,
        })

    return render(request, get_template(request.user, 'lancamento_notas'), {
        'disciplinas_notas': disciplinas_notas,
    })


@login_required
@require_POST
def avaliacao_create(request, disciplina_pk):
    disciplina = get_object_or_404(
        Disciplina,
        pk=disciplina_pk,
        usuario=request.user,
    )
    form = AvaliacaoForm(
        request.POST,
        disciplina=disciplina,
        prefix=f'avaliacao-{disciplina.pk}',
    )

    if form.is_valid():
        avaliacao = form.save()
        recalcular_media_final(disciplina)
        return JsonResponse({
            'ok': True,
            'avaliacao': {
                'id': avaliacao.pk,
                'nome': avaliacao.nome,
            },
        })

    return JsonResponse({
        'ok': False,
        'errors': form.errors.get_json_data(),
    }, status=400)


@login_required
@require_POST
def avaliacao_lancar_nota(request, avaliacao_pk):
    avaliacao = get_object_or_404(
        Avaliacao.objects.select_related('disciplina_id'),
        pk=avaliacao_pk,
        disciplina_id__usuario=request.user,
        nota__isnull=True,
    )
    form = LancarNotaForm(request.POST, instance=avaliacao)

    if form.is_valid():
        avaliacao = form.save()
        recalcular_media_final(avaliacao.disciplina_id)
        return JsonResponse({
            'ok': True,
            'nota': str(avaliacao.nota),
        })

    return JsonResponse({
        'ok': False,
        'errors': form.errors.get_json_data(),
    }, status=400)
















