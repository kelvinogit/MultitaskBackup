from django import forms
from pathlib import Path
from zipfile import BadZipFile, ZipFile
from .models import (
    Disciplina, Atividade, Projeto, ParticipacaoProjeto, Avaliacao, Turma,
    PublicacaoTurma, ComentarioTurma,
)

class DisciplinaForm(forms.ModelForm):
    class Meta:
        model = Disciplina
        fields = ['nome', 'professor', 'semestre', 'descricao', 'nota_necessaria']

class AtividadesForm(forms.ModelForm):
    class Meta:
        model = Atividade
        fields = ['titulo', 'descricao', 'disciplina', 'tipo', 'prazo', 'prioridade', 'status', 'observacoes']
        widgets = {
            'prazo': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
        }

    def __init__(self, *args, usuario=None, **kwargs):
        super().__init__(*args, **kwargs)
        # Um usuário só pode vincular atividades às próprias disciplinas
        if usuario is not None:
            self.fields['disciplina'].queryset = Disciplina.objects.filter(usuario=usuario)

class ProjetoForm(forms.ModelForm):
    class Meta:
        model = Projeto
        fields = ['nome', 'descricao', 'prazo', 'status', 'feitos']
        widgets = {
            'prazo': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
        }
class ParticipacaoProjetoForm(forms.ModelForm):
    class Meta:
        model = ParticipacaoProjeto
        fields =['usuario','tarefa', 'projeto']

    def __init__(self, *args, responsavel=None, **kwargs):
        super().__init__(*args, **kwargs)
        if responsavel is not None:
            self.fields['projeto'].queryset = Projeto.objects.filter(responsavel=responsavel)


class AvaliacaoForm(forms.ModelForm):
    class Meta:
        model = Avaliacao
        fields = ['nome', 'peso', 'data', 'nota']
        widgets = {
            'peso': forms.NumberInput(attrs={'min': '0.01', 'step': '0.01'}),
            'data': forms.DateInput(attrs={'type': 'date'}),
            'nota': forms.NumberInput(attrs={'min': '0', 'max': '10', 'step': '0.01'}),
        }

    def __init__(self, *args, disciplina, **kwargs):
        self.disciplina = disciplina
        kwargs.setdefault('instance', Avaliacao(disciplina_id=disciplina))
        super().__init__(*args, **kwargs)

    def clean_nome(self):
        nome = self.cleaned_data['nome']
        avaliacoes = Avaliacao.objects.filter(
            disciplina_id=self.disciplina,
            nome=nome,
        )
        if self.instance.pk:
            avaliacoes = avaliacoes.exclude(pk=self.instance.pk)
        if avaliacoes.exists():
            raise forms.ValidationError(
                'Já existe uma avaliação com esse nome nesta disciplina.'
            )
        return nome

    def save(self, commit=True):
        avaliacao = super().save(commit=False)
        avaliacao.disciplina_id = self.disciplina
        if commit:
            avaliacao.save()
        return avaliacao


class LancarNotaForm(forms.ModelForm):
    nota = forms.DecimalField(
        min_value=0,
        max_value=10,
        max_digits=4,
        decimal_places=2,
        widget=forms.NumberInput(attrs={
            'min': '0',
            'max': '10',
            'step': '0.01',
        }),
    )

    class Meta:
        model = Avaliacao
        fields = ['nota']


class TurmaForm(forms.ModelForm):
    class Meta:
        model = Turma
        fields = [
            'nome', 'descricao', 'codigo',
            'membros_podem_anexar', 'membros_podem_publicar_avisos',
        ]
        widgets = {
            'nome': forms.TextInput(attrs={'maxlength': 150}),
            'descricao': forms.Textarea(attrs={'rows': 4}),
            'codigo': forms.TextInput(attrs={'maxlength': 30}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['membros_podem_anexar'].label = 'Permitir anexos de membros'
        self.fields['membros_podem_publicar_avisos'].label = 'Permitir avisos de membros'

    def clean_codigo(self):
        return self.cleaned_data['codigo'].strip().upper()


class BuscaUsuarioTurmaForm(forms.Form):
    busca = forms.CharField(
        required=False,
        max_length=120,
        widget=forms.SearchInput(attrs={
            'placeholder': 'Buscar por nome ou e-mail',
            'autocomplete': 'off',
        }),
    )


class EnviarConviteTurmaForm(forms.Form):
    convidado_id = forms.IntegerField(widget=forms.HiddenInput)
    mensagem = forms.CharField(
        required=False,
        max_length=500,
        widget=forms.Textarea(attrs={
            'rows': 2,
            'placeholder': 'Mensagem opcional para o convite',
        }),
    )


class PublicacaoTurmaForm(forms.ModelForm):
    TAMANHO_MAXIMO_ARQUIVO = 6 * 1024 * 1024
    TIPOS_COM_ARQUIVO = {
        PublicacaoTurma.Tipo.SLIDE: {'.pptx'},
        PublicacaoTurma.Tipo.PDF: {'.pdf'},
        PublicacaoTurma.Tipo.DOCUMENTO: {'.docx'},
    }
    arquivo = forms.FileField(
        required=False,
        help_text='PDF, PowerPoint ou Word; tamanho máximo de 6 MB.',
        widget=forms.ClearableFileInput(attrs={'accept': '.pdf,.pptx,.docx'}),
    )

    class Meta:
        model = PublicacaoTurma
        fields = ['tipo', 'titulo', 'conteudo', 'url']
        widgets = {
            'titulo': forms.TextInput(attrs={'maxlength': 180}),
            'conteudo': forms.Textarea(attrs={'rows': 5, 'maxlength': 10000}),
            'url': forms.URLInput(attrs={'maxlength': 500, 'placeholder': 'https://'}),
        }

    def clean(self):
        dados = super().clean()
        tipo = dados.get('tipo')
        conteudo = (dados.get('conteudo') or '').strip()
        url = (dados.get('url') or '').strip()
        arquivo = self.files.get('arquivo')
        nome_arquivo = arquivo.name if arquivo else getattr(self.instance, 'arquivo_nome', '')
        extensao = Path(nome_arquivo).suffix.lower()

        if tipo in self.TIPOS_COM_ARQUIVO:
            if not arquivo and not getattr(self.instance, 'arquivo_path', ''):
                self.add_error('arquivo', 'Anexe o arquivo correspondente ao tipo escolhido.')
            if extensao not in self.TIPOS_COM_ARQUIVO[tipo]:
                self.add_error('arquivo', 'A extensão do arquivo não corresponde ao tipo escolhido.')
            if arquivo:
                if arquivo.size > self.TAMANHO_MAXIMO_ARQUIVO:
                    self.add_error('arquivo', 'O arquivo deve ter no máximo 6 MB.')
                elif not self._assinatura_valida(arquivo, extensao):
                    self.add_error('arquivo', 'O conteúdo não corresponde a um arquivo válido desse tipo.')
        elif arquivo:
            self.add_error('arquivo', 'Escolha Slide, PDF ou Documento para anexar um arquivo.')
        elif getattr(self.instance, 'arquivo_path', ''):
            self.add_error('tipo', 'Para manter o anexo, mantenha o tipo correspondente ao arquivo.')

        if tipo == PublicacaoTurma.Tipo.LINK and not url:
            self.add_error('url', 'Informe o endereço do link.')
        elif tipo not in self.TIPOS_COM_ARQUIVO and tipo != PublicacaoTurma.Tipo.LINK and not conteudo:
            self.add_error('conteudo', 'Escreva o conteúdo da publicação.')
        if tipo != PublicacaoTurma.Tipo.LINK and url:
            self.add_error('url', 'Links devem ser publicados como “Link externo”.')
        return dados

    @staticmethod
    def _assinatura_valida(arquivo, extensao):
        try:
            if extensao == '.pdf':
                return arquivo.read(5) == b'%PDF-'
            arquivo.seek(0)
            with ZipFile(arquivo) as pacote:
                nomes = set(pacote.namelist())
                if '[Content_Types].xml' not in nomes:
                    return False
                if extensao == '.pptx':
                    return 'ppt/presentation.xml' in nomes
                if extensao == '.docx':
                    return 'word/document.xml' in nomes
                return False
        except (BadZipFile, OSError):
            return False
        finally:
            arquivo.seek(0)


class ComentarioTurmaForm(forms.ModelForm):
    class Meta:
        model = ComentarioTurma
        fields = ['conteudo']
        widgets = {
            'conteudo': forms.Textarea(attrs={
                'rows': 2,
                'maxlength': 3000,
                'placeholder': 'Escreva um comentário acadêmico…',
            }),
        }
