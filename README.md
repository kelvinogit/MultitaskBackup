# Multitask — Guia do usuário

A aplicação organiza a rotina acadêmica conforme o curso associado à conta.

## Acesso

Entre com seu e-mail e senha. O curso vinculado à conta direciona para a área correspondente.

## Recursos compartilhados

- **Disciplinas:** cadastro e consulta de disciplinas, professor, semestre, descrição e nota de corte.
- **Atividades:** cadastro, prazo, prioridade e status. Uma atividade pode ser associada a uma disciplina.
- **Notas:** cadastro de avaliações por disciplina, com peso e data. Uma avaliação pode ficar pendente até que a nota seja lançada.
- **Projetos:** cadastro e acompanhamento de status e progresso, com lista de integrantes e suas tarefas.
- **Calendário:** visualização mensal, semanal e diária dos prazos das atividades e projetos do usuário, disponível nos módulos de Administração, Engenharia Agronômica e Ciências Contábeis. A agenda é somente para consulta; atividades aparecem pela data de prazo e projetos com prazo informado aparecem pela data definida no cadastro. A consulta é compartilhada pelo `core`, enquanto cada módulo usa seu próprio template e arquivos estáticos.

Cada usuário consulta seus próprios registros. As telas variam por curso, mas usam esses módulos compartilhados.

## Diferenças entre os dashboards

### Administração

Mostra indicadores de média e risco por disciplina, resumo de atividades e projetos. No dashboard, é possível marcar atividades como concluídas, atualizar o progresso dos projetos e administrar integrantes.

### Engenharia Agronômica

Compara médias e notas de corte por disciplina, mostra o resumo de atividades e lista atividades concluídas sem permitir alteração pelo dashboard. Apresenta projetos com progresso, equipe e uma fase estimada do ciclo agrícola.

### Ciências Contábeis

Apresenta um balancete com corte, média, saldo e situação; calcula o índice de solvência; organiza atividades concluídas e pendentes por prazo; e mostra a execução dos projetos. O dashboard é somente para consulta.

> Este guia descreve as funcionalidades presentes no código do projeto. A disponibilidade em um ambiente publicado depende de a versão correspondente estar implantada.

## Turmas

O módulo de Turmas está disponível para Engenharia Agronômica, Administração e Ciências Contábeis. Um usuário pode criar e administrar turmas, convidar colegas do mesmo curso, consultar membros e convites, aceitar ou recusar convites, sair de uma turma e arquivá-la. O proprietário também pode remover membros.

Os convites expiram dez dias após o envio. Convites, respostas, expirações e alterações de participação geram notificações dentro do sistema. Turmas arquivadas permanecem disponíveis para consulta, mas não aceitam novas alterações de membros.

A lógica de dados, permissões, convites, mural e notificações fica centralizada no aplicativo `core`. `get_template()` seleciona a interface conforme o curso. Os templates ficam em `templates/agronomico`, `templates/admin` e `templates/contabeis`; os estilos e scripts específicos ficam, respectivamente, em `static/css/agro` e `static/js/agro`, `static/css/admin` e `static/js/admin`, e `static/css/contabeis` e `static/js/contabeis`. Assim, os cursos compartilham as regras e os dados, mantendo arquivos de apresentação próprios.

Em todas as três áreas, a busca de colegas é dinâmica, limitada a 25 resultados e mostra apenas o nome de contas ativas do mesmo curso. As notificações podem ser abertas diretamente, marcadas uma a uma ou em conjunto. Um aviso visual aparece quando uma notificação nova chega enquanto o usuário está conectado.

Os avisos ao vivo usam Django Channels sobre ASGI e uma conexão WebSocket autenticada pela sessão do Django. O servidor envia cada evento somente ao grupo privado do destinatário, depois de gravar a notificação no banco. Em desenvolvimento, a camada em memória permite experimentar o fluxo. No ambiente publicado, configure `REDIS_URL` apontando para um serviço Redis compatível: a camada em memória não compartilha eventos entre processos. Sem `REDIS_URL` e com `DEBUG=False`, o restante do site funciona, mas o WebSocket fica desativado. O serviço Redis não é criado automaticamente pelo código.

O mural da turma permite publicar anotações, avisos, links externos, slides `.pptx`, PDFs e documentos `.docx`. Arquivos têm limite de 6 MB e são guardados em um bucket privado do Supabase Storage. O download passa pelo backend e exige que o usuário seja membro ativo da turma. Configure no ambiente do servidor `SUPABASE_URL`, `SUPABASE_STORAGE_BUCKET` e `SUPABASE_SERVICE_ROLE_KEY`; a chave de serviço deve permanecer secreta e nunca deve ser enviada ao navegador nem adicionada ao repositório. O proprietário pode fixar publicações e moderar publicações e comentários; membros ativos podem comentar, responder e editar ou remover o próprio conteúdo. O proprietário controla na edição da turma se membros podem anexar arquivos ou publicar avisos; ambos ficam restritos ao proprietário por padrão. Novas publicações, comentários e avisos geram notificações ao vivo para os demais participantes pertinentes.
