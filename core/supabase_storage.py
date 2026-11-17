"""Acesso servidor-servidor ao bucket privado do mural de turmas."""

import json
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from django.conf import settings


class SupabaseStorageError(Exception):
    pass


def _configurar():
    base_url = settings.SUPABASE_URL.rstrip('/')
    bucket = settings.SUPABASE_STORAGE_BUCKET
    chave = settings.SUPABASE_SERVICE_ROLE_KEY
    if not base_url or not bucket or not chave:
        raise SupabaseStorageError(
            'Configure SUPABASE_URL, SUPABASE_STORAGE_BUCKET e '
            'SUPABASE_SERVICE_ROLE_KEY para usar os anexos do mural.'
        )
    return base_url, bucket, chave


def _chamar_storage(metodo, recurso, corpo=None, tipo_conteudo=None):
    base_url, _bucket, chave = _configurar()
    cabecalhos = {
        'apikey': chave,
        'Authorization': f'Bearer {chave}',
    }
    if tipo_conteudo:
        cabecalhos['Content-Type'] = tipo_conteudo
    elif corpo is not None:
        cabecalhos['Content-Type'] = 'application/json'
    requisicao = Request(
        f'{base_url}/storage/v1/{recurso.lstrip("/")}',
        data=corpo,
        headers=cabecalhos,
        method=metodo,
    )
    try:
        with urlopen(requisicao, timeout=30) as resposta:
            return resposta.read()
    except HTTPError as erro:
        # Não repassa o corpo do serviço ou cabeçalhos, que poderiam conter
        # detalhes internos, para a interface do usuário.
        raise SupabaseStorageError(
            f'O Supabase Storage recusou a operação (HTTP {erro.code}).'
        ) from erro
    except (URLError, TimeoutError, OSError) as erro:
        raise SupabaseStorageError(
            'Não foi possível conectar ao Supabase Storage.'
        ) from erro


def enviar_arquivo(caminho, arquivo, content_type):
    _base_url, bucket, _chave = _configurar()
    bucket_seguro = quote(bucket, safe='')
    caminho_seguro = quote(caminho, safe='/')
    return _chamar_storage(
        'POST',
        f'object/{bucket_seguro}/{caminho_seguro}',
        corpo=arquivo,
        tipo_conteudo=content_type,
    )


def baixar_arquivo(caminho):
    _base_url, bucket, _chave = _configurar()
    bucket_seguro = quote(bucket, safe='')
    caminho_seguro = quote(caminho, safe='/')
    return _chamar_storage(
        'GET',
        f'object/authenticated/{bucket_seguro}/{caminho_seguro}',
    )


def excluir_arquivo(caminho):
    _base_url, bucket, _chave = _configurar()
    bucket_seguro = quote(bucket, safe='')
    corpo = json.dumps({'prefixes': [caminho]}).encode('utf-8')
    return _chamar_storage(
        'DELETE',
        f'object/{bucket_seguro}',
        corpo=corpo,
    )
