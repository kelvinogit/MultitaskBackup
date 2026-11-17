import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0019_conviteturma_turma_participacaoturma_notificacao_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterField(
            model_name='notificacao',
            name='tipo',
            field=models.CharField(choices=[('convite', 'Convite recebido'), ('convite_aceito', 'Convite aceito'), ('convite_recusado', 'Convite recusado'), ('convite_cancelado', 'Convite cancelado'), ('convite_expirado', 'Convite expirado'), ('membro_removido', 'Remoção da turma'), ('membro_saiu', 'Saída da turma'), ('mural_interacao', 'Interação no mural')], max_length=20),
        ),
        migrations.AddField(
            model_name='turma',
            name='membros_podem_anexar',
            field=models.BooleanField(default=False, help_text='Permite que membros comuns anexem arquivos ao mural.'),
        ),
        migrations.AddField(
            model_name='turma',
            name='membros_podem_publicar_avisos',
            field=models.BooleanField(default=False, help_text='Permite que membros comuns publiquem avisos para a turma.'),
        ),
        migrations.CreateModel(
            name='PublicacaoTurma',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('tipo', models.CharField(choices=[('anotacao', 'Anotação'), ('link', 'Link externo'), ('aviso', 'Aviso'), ('slide', 'Slide'), ('pdf', 'Arquivo PDF'), ('documento', 'Documento')], default='anotacao', max_length=12)),
                ('titulo', models.CharField(blank=True, max_length=180)),
                ('conteudo', models.TextField(blank=True, max_length=10000)),
                ('url', models.URLField(blank=True, max_length=500)),
                ('arquivo_path', models.CharField(blank=True, max_length=500)),
                ('arquivo_nome', models.CharField(blank=True, max_length=255)),
                ('arquivo_content_type', models.CharField(blank=True, max_length=100)),
                ('fixada', models.BooleanField(default=False)),
                ('criada_em', models.DateTimeField(auto_now_add=True)),
                ('atualizada_em', models.DateTimeField(auto_now=True)),
                ('autor', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='publicacoes_turma', to=settings.AUTH_USER_MODEL)),
                ('turma', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='publicacoes', to='core.turma')),
            ],
            options={'ordering': ['-fixada', '-criada_em', '-pk']},
        ),
        migrations.CreateModel(
            name='ComentarioTurma',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('conteudo', models.TextField(max_length=3000)),
                ('criada_em', models.DateTimeField(auto_now_add=True)),
                ('atualizada_em', models.DateTimeField(auto_now=True)),
                ('autor', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='comentarios_turma', to=settings.AUTH_USER_MODEL)),
                ('publicacao', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='comentarios', to='core.publicacaoturma')),
                ('resposta_a', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='respostas', to='core.comentarioturma')),
            ],
            options={'ordering': ['criada_em', 'pk']},
        ),
        migrations.AddField(
            model_name='notificacao',
            name='publicacao',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='notificacoes', to='core.publicacaoturma'),
        ),
        migrations.AddField(
            model_name='notificacao',
            name='comentario',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='notificacoes', to='core.comentarioturma'),
        ),
    ]
