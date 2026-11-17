from django.db import models
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.core.validators import MinValueValidator, MaxValueValidator
from decimal import Decimal
from datetime import timedelta
from django.utils import timezone

# Create your models here.

class Curso(models.Model):
    nome = models.CharField(max_length=150, unique=True)
    slug = models.CharField(max_length=150, unique=True)
    class Meta: 
       ordering = ['nome']

    def __str__(self):
        return self.nome

class Disciplina(models.Model):
    nome = models.CharField(max_length=150)
    professor = models.CharField(max_length=150, blank=True)
    semestre = models.CharField(max_length=20, blank=True)
    descricao = models.TextField(blank=True)
    usuario = models.ForeignKey(
        'accounts.User',
        on_delete=models.CASCADE,
        related_name='disciplinas',
    )
    
    media_final = models.DecimalField(
    max_digits=4,
    decimal_places=2,
    null=True,
    validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('10'))],
)
    nota_necessaria = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('0'))],
        verbose_name='Nota necessária',
    )

    class Meta:
        ordering = ['nome']

    def __str__(self):
        return self.nome


class Atividade(models.Model):
    class Tipo(models.TextChoices):
        TRABALHO = 'trabalho', 'Trabalho'
        EXERCICIO = 'exercicio', 'Exercício'
        COMPLEMENTAR = 'complementar', 'Atividade complementar'
        OUTROS = 'outros', 'Outros'

    class Prioridade(models.TextChoices):
        BAIXA = 'baixa', 'Baixa'
        MEDIA = 'media', 'Média'
        ALTA = 'alta', 'Alta'

    class Status(models.TextChoices):
        PENDENTE = 'pendente', 'Pendente'
        ANDAMENTO = 'andamento', 'Em andamento'
        CONCLUIDA = 'concluida', 'Concluída'
        ATRASADA = 'atrasada', 'Atrasada'


    titulo = models.CharField(max_length=200)
    descricao = models.TextField(blank=True)
    disciplina = models.ForeignKey(
        Disciplina,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='atividades',
    )

    tipo = models.CharField(max_length=20, choices=Tipo.choices, default=Tipo.OUTROS)
    prazo = models.DateTimeField()
    prioridade = models.CharField(max_length=10, choices=Prioridade.choices, default=Prioridade.MEDIA)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.PENDENTE)
    observacoes = models.TextField(blank=True)
    usuario = models.ForeignKey(
        'accounts.User',
        on_delete=models.CASCADE,
        related_name='atividades',
    )

    modulo_content_type = models.ForeignKey(
        ContentType,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+'

    )
    modulo_object_id = models.PositiveIntegerField(null=True, blank=True)
    modulo_objeto = GenericForeignKey('modulo_content_type', 'modulo_object_id')

    

    class Meta:
        ordering = ['prazo']

    def __str__(self):
        return self.titulo

    @property
    def esta_atrasada(self):
        from django.utils import timezone
        return self.status != self.Status.CONCLUIDA and self.prazo < timezone.now()

    def sincronizar_status_atraso(self, salvar=True):

        if self.esta_atrasada and self.status != self.Status.ATRASADA:
            self.status = self.Status.ATRASADA
            if salvar:
                self.save(update_fields=['status'])
            return self.status

class Projeto(models.Model):
    class Status(models.TextChoices):
        PLANEJAMENTO = 'planejamento', 'Planejamento'
        ANDAMENTO = 'andamento', 'Em andamento'
        CONCLUIDO = 'concluido', 'Concluído'
        ATRASADO = 'atrasado', 'Atrasado'
    nome = models.CharField(max_length=200)
    descricao = models.TextField(blank=True)
    prazo = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.PLANEJAMENTO)
    progresso = models.PositiveSmallIntegerField(
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text='Percentual de progresso (0 a 100)',

    )

    responsavel = models.ForeignKey(
        'accounts.User',
        on_delete=models.CASCADE,
        related_name='projetos_criados',
    )

    feitos = models.CharField(max_length=500, blank=True)

    def definir_progresso(self):
       if self.status == self.Status.PLANEJAMENTO:
        self.progresso = 20
       elif self.status == self.Status.ANDAMENTO:
        self.progresso = 60
       elif self.status == self.Status.CONCLUIDO:
        self.progresso = 100 
       return self.progresso

    @property
    def esta_atrasado(self):
        from django.utils import timezone
        return self.status != self.Status.CONCLUIDO and self.prazo and self.prazo < timezone.now()

    def __str__(self):
        return self.nome

    



class ParticipacaoProjeto(models.Model):
     projeto = models.ForeignKey(
         Projeto,
         on_delete=models.CASCADE,
         related_name='participacoes',
     )

     usuario = models.CharField(max_length=100)
     tarefa = models.CharField(max_length=255, blank=True)
     concluida = models.BooleanField(default=True)

     class Meta: 
         unique_together = ('projeto', 'usuario')

     def __str__(self):
         return f'{self.usuario} em {self.projeto}'


class Avaliacao(models.Model):
    disciplina_id = models.ForeignKey(
        Disciplina,
        on_delete=models.CASCADE,
        null=True,
        related_name='disciplinas_notas',
    )
    nome = models.CharField(max_length=150) 
    nota = models.DecimalField(
        max_digits=4, decimal_places=2,
        null=True, blank=True,
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('10'))],
        help_text='Deixe vazio enquanto a nota não saiu.',
    )
    peso = models.DecimalField(
        max_digits=5, decimal_places=2,
        default=Decimal('1.00'),
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    data = models.DateField(null=True, blank=True) 

    class Meta:
        ordering = ['data', 'nome']
        unique_together = ('disciplina_id', 'nome')

    def __str__(self):
        return f'{self.nome} - {self.disciplina}'

    @property
    def lancada(self):
        return self.nota is not None


class Turma(models.Model):
    class Status(models.TextChoices):
        ATIVA = 'ativa', 'Ativa'
        ARQUIVADA = 'arquivada', 'Arquivada'

    nome = models.CharField(max_length=150)
    descricao = models.TextField(blank=True)
    codigo = models.CharField(max_length=30, blank=True, default='')
    membros_podem_anexar = models.BooleanField(
        default=False,
        help_text='Permite que membros comuns anexem arquivos ao mural.',
    )
    membros_podem_publicar_avisos = models.BooleanField(
        default=False,
        help_text='Permite que membros comuns publiquem avisos para a turma.',
    )
    curso = models.ForeignKey(
        Curso,
        on_delete=models.PROTECT,
        related_name='turmas',
    )
    proprietario = models.ForeignKey(
        'accounts.User',
        on_delete=models.CASCADE,
        related_name='turmas_proprietario',
    )
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.ATIVA,
    )
    criada_em = models.DateTimeField(auto_now_add=True)
    atualizada_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-atualizada_em', 'nome']
        constraints = [
            models.UniqueConstraint(
                fields=['curso', 'codigo'],
                condition=~models.Q(codigo=''),
                name='uniq_turma_codigo_curso_nao_vazio',
            ),
        ]

    def __str__(self):
        return self.nome


class ParticipacaoTurma(models.Model):
    class Papel(models.TextChoices):
        PROPRIETARIO = 'proprietario', 'Proprietário'
        MEMBRO = 'membro', 'Membro'

    class Status(models.TextChoices):
        ATIVA = 'ativa', 'Ativa'
        REMOVIDA = 'removida', 'Removida'
        SAIU = 'saiu', 'Saiu da turma'

    turma = models.ForeignKey(
        Turma,
        on_delete=models.CASCADE,
        related_name='participacoes',
    )
    usuario = models.ForeignKey(
        'accounts.User',
        on_delete=models.CASCADE,
        related_name='participacoes_turma',
    )
    papel = models.CharField(max_length=16, choices=Papel.choices, default=Papel.MEMBRO)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ATIVA)
    adicionado_por = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='participacoes_turma_adicionadas',
    )
    entrou_em = models.DateTimeField(default=timezone.now)
    saiu_em = models.DateTimeField(null=True, blank=True)
    atualizada_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['entrou_em', 'pk']
        constraints = [
            models.UniqueConstraint(
                fields=['turma', 'usuario'],
                name='uniq_usuario_por_turma',
            ),
        ]

    def __str__(self):
        return f'{self.usuario} em {self.turma}'


class ConviteTurma(models.Model):
    class Status(models.TextChoices):
        PENDENTE = 'pendente', 'Pendente'
        ACEITO = 'aceito', 'Aceito'
        RECUSADO = 'recusado', 'Recusado'
        CANCELADO = 'cancelado', 'Cancelado'
        EXPIRADO = 'expirado', 'Expirado'

    DIAS_PARA_EXPIRAR = 10

    turma = models.ForeignKey(
        Turma,
        on_delete=models.CASCADE,
        related_name='convites',
    )
    convidado = models.ForeignKey(
        'accounts.User',
        on_delete=models.CASCADE,
        related_name='convites_turma_recebidos',
    )
    enviado_por = models.ForeignKey(
        'accounts.User',
        on_delete=models.CASCADE,
        related_name='convites_turma_enviados',
    )
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDENTE)
    mensagem = models.TextField(blank=True)
    enviado_em = models.DateTimeField(default=timezone.now)
    expira_em = models.DateTimeField(null=True, blank=True)
    respondido_em = models.DateTimeField(null=True, blank=True)
    cancelado_em = models.DateTimeField(null=True, blank=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-enviado_em']
        constraints = [
            models.UniqueConstraint(
                fields=['turma', 'convidado'],
                condition=models.Q(status='pendente'),
                name='uniq_convite_pendente_turma_usuario',
            ),
        ]

    def save(self, *args, **kwargs):
        if self.expira_em is None:
            self.expira_em = self.enviado_em + timedelta(days=self.DIAS_PARA_EXPIRAR)
        super().save(*args, **kwargs)

    def expirar_se_necessario(self, agora=None):
        agora = agora or timezone.now()
        if (
            self.status == self.Status.PENDENTE
            and self.expira_em is not None
            and agora >= self.expira_em
        ):
            self.status = self.Status.EXPIRADO
            self.save(update_fields=['status', 'atualizado_em'])
            return True
        return False

    def __str__(self):
        return f'{self.turma} — {self.convidado} ({self.get_status_display()})'


class PublicacaoTurma(models.Model):
    class Tipo(models.TextChoices):
        ANOTACAO = 'anotacao', 'Anotação'
        LINK = 'link', 'Link externo'
        AVISO = 'aviso', 'Aviso'
        SLIDE = 'slide', 'Slide'
        PDF = 'pdf', 'Arquivo PDF'
        DOCUMENTO = 'documento', 'Documento'

    turma = models.ForeignKey(
        Turma,
        on_delete=models.CASCADE,
        related_name='publicacoes',
    )
    autor = models.ForeignKey(
        'accounts.User',
        on_delete=models.CASCADE,
        related_name='publicacoes_turma',
    )
    tipo = models.CharField(max_length=12, choices=Tipo.choices, default=Tipo.ANOTACAO)
    titulo = models.CharField(max_length=180, blank=True)
    conteudo = models.TextField(max_length=10000, blank=True)
    url = models.URLField(max_length=500, blank=True)
    arquivo_path = models.CharField(max_length=500, blank=True)
    arquivo_nome = models.CharField(max_length=255, blank=True)
    arquivo_content_type = models.CharField(max_length=100, blank=True)
    fixada = models.BooleanField(default=False)
    criada_em = models.DateTimeField(auto_now_add=True)
    atualizada_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-fixada', '-criada_em', '-pk']

    def __str__(self):
        return self.titulo or f'{self.get_tipo_display()} — {self.turma}'


class ComentarioTurma(models.Model):
    publicacao = models.ForeignKey(
        PublicacaoTurma,
        on_delete=models.CASCADE,
        related_name='comentarios',
    )
    autor = models.ForeignKey(
        'accounts.User',
        on_delete=models.CASCADE,
        related_name='comentarios_turma',
    )
    resposta_a = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='respostas',
    )
    conteudo = models.TextField(max_length=3000)
    criada_em = models.DateTimeField(auto_now_add=True)
    atualizada_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['criada_em', 'pk']

    def __str__(self):
        return f'Comentário de {self.autor} na publicação {self.publicacao_id}'


class Notificacao(models.Model):
    class Tipo(models.TextChoices):
        CONVITE = 'convite', 'Convite recebido'
        CONVITE_ACEITO = 'convite_aceito', 'Convite aceito'
        CONVITE_RECUSADO = 'convite_recusado', 'Convite recusado'
        CONVITE_CANCELADO = 'convite_cancelado', 'Convite cancelado'
        CONVITE_EXPIRADO = 'convite_expirado', 'Convite expirado'
        MEMBRO_REMOVIDO = 'membro_removido', 'Remoção da turma'
        MEMBRO_SAIU = 'membro_saiu', 'Saída da turma'
        MURAL_INTERACAO = 'mural_interacao', 'Interação no mural'

    destinatario = models.ForeignKey(
        'accounts.User',
        on_delete=models.CASCADE,
        related_name='notificacoes',
    )
    remetente = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notificacoes_enviadas',
    )
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    titulo = models.CharField(max_length=160)
    mensagem = models.TextField()
    turma = models.ForeignKey(
        Turma,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notificacoes',
    )
    convite = models.ForeignKey(
        ConviteTurma,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notificacoes',
    )
    publicacao = models.ForeignKey(
        PublicacaoTurma,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notificacoes',
    )
    comentario = models.ForeignKey(
        ComentarioTurma,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notificacoes',
    )
    lida = models.BooleanField(default=False)
    criada_em = models.DateTimeField(auto_now_add=True)
    lida_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-criada_em']

    def __str__(self):
        return f'{self.titulo} — {self.destinatario}'








        

        



    
        


    

    
        

        
    

    
    
   

    




