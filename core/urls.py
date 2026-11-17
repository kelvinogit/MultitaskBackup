from django.urls import path, include
from . import views

app_name = 'core'  

urlpatterns = [
    path('', views.index, name="index"),
    path('dashboard/', views.dashboard, name="dashboard"),
    path('calendario/', views.calendario, name='calendario'),

    path('turmas/', views.turmas_list, name='turmas_list'),
    path('turmas/criar/', views.turma_form, name='turma_create'),
    path('turmas/<int:pk>/', views.turma_detail, name='turma_detail'),
    path('turmas/<int:pk>/mural/publicar/', views.turma_publicacao_criar, name='turma_publicacao_criar'),
    path('turmas/<int:pk>/mural/<int:publicacao_pk>/editar/', views.turma_publicacao_editar, name='turma_publicacao_editar'),
    path('turmas/<int:pk>/mural/<int:publicacao_pk>/excluir/', views.turma_publicacao_excluir, name='turma_publicacao_excluir'),
    path('turmas/<int:pk>/mural/<int:publicacao_pk>/fixar/', views.turma_publicacao_fixar, name='turma_publicacao_fixar'),
    path('turmas/<int:pk>/mural/<int:publicacao_pk>/comentar/', views.turma_comentario_criar, name='turma_comentario_criar'),
    path('turmas/<int:pk>/mural/<int:publicacao_pk>/arquivo/', views.turma_arquivo_baixar, name='turma_arquivo_baixar'),
    path('turmas/<int:pk>/mural/comentarios/<int:comentario_pk>/editar/', views.turma_comentario_editar, name='turma_comentario_editar'),
    path('turmas/<int:pk>/mural/comentarios/<int:comentario_pk>/excluir/', views.turma_comentario_excluir, name='turma_comentario_excluir'),
    path('turmas/<int:pk>/editar/', views.turma_form, name='turma_edit'),
    path('turmas/<int:pk>/membros/', views.turma_membros, name='turma_membros'),
    path('turmas/<int:pk>/usuarios/buscar/', views.turma_buscar_usuarios, name='turma_buscar_usuarios'),
    path('turmas/<int:pk>/convidar/', views.turma_convidar, name='turma_convidar'),
    path('turmas/<int:pk>/arquivar/', views.turma_arquivar, name='turma_arquivar'),
    path(
        'turmas/<int:pk>/convites/<int:convite_pk>/cancelar/',
        views.convite_cancelar,
        name='convite_cancelar',
    ),
    path(
        'turmas/<int:pk>/membros/<int:participacao_pk>/remover/',
        views.turma_membro_remover,
        name='turma_membro_remover',
    ),
    path('turmas/<int:pk>/sair/', views.turma_sair, name='turma_sair'),
    path(
        'convites/turmas/<int:pk>/<str:resposta>/',
        views.convite_responder,
        name='convite_responder',
    ),
    path('convites/turmas/', views.convites_turmas, name='convites_turmas'),
    path('notificacoes/turmas/', views.notificacoes_turmas, name='notificacoes_turmas'),
    path('notificacoes/turmas/contagem/', views.notificacoes_contagem, name='notificacoes_contagem'),
    path('notificacoes/turmas/marcar-todas-lidas/', views.notificacoes_marcar_todas_lidas, name='notificacoes_marcar_todas_lidas'),
    path('notificacoes/turmas/<int:pk>/abrir/', views.notificacao_abrir, name='notificacao_abrir'),
    path(
        'notificacoes/turmas/<int:pk>/lida/',
        views.notificacao_marcar_lida,
        name='notificacao_marcar_lida',
    ),


    path('atividades/', views.atividades_list, name='atividade_list'),
    path('atividades/nova/', views.atividade_create, name='atividade_create'),
    path('atividades/<int:pk>/', views.atividade_detail, name='atividade_detail'),
    path('atividades/<int:pk>/editar/', views.atividade_update, name='atividade_update'),
    path('atividades/<int:pk>/finalizar/', views.atividade_finalizar, name='atividade_finalizar'),
    path('atividades/<int:pk>/alternar-conclusao/', views.atividade_alternar_conclusao, name='atividade_alternar_conclusao'),
    path('atividades/<int:pk>/excluir/', views.atividade_delete, name='atividade_delete'),
    path('projetos/', views.projetos_list, name='projeto_list'),
    path('projetos/novo/', views.projeto_create, name='projeto_create'),
    path('projetos/integrante/novo', views.projeto_add_integrante, name='projeto_add_integrante'),
    path('projetos/integrante/<int:pk>/delete', views.projeto_delete_integrante, name='projeto_delete_integrante'),
    path('projetos/<int:pk>/editar', views.projeto_update, name='projeto_update'),
    path('projetos/<int:pk>/delete', views.projeto_delete, name='projeto_delete'),
    path('projetos/<int:pk>/progresso/', views.projeto_atualizar_progresso, name='projeto_atualizar_progresso'),
    path('projetos/<int:pk>/integrantes/novo/', views.projeto_add_integrante_dashboard, name='projeto_add_integrante_dashboard'),
    path('painel/', views.painel_projeto, name='painel_projeto'),
    path('disciplinas/', views.disciplinas_list, name='disciplina_list'),
    path('disciplinas/nova/', views.disciplina_create, name='disciplina_create'),
    path('disciplinas/<int:pk>/excluir', views.disciplina_delete, name='disciplina_delete'),
    path('disciplinas/<int:pk>/editar/', views.disciplina_update, name='disciplina_update'),
    path('notas/', views.notas_amostragen, name='notas_list'),
    path(
        'notas/<int:disciplina_pk>/avaliacoes/nova/',
        views.avaliacao_create,
        name='avaliacao_create',
    ),
    path(
        'notas/avaliacoes/<int:avaliacao_pk>/nota/',
        views.avaliacao_lancar_nota,
        name='avaliacao_lancar_nota',
    ),
]
  
   

