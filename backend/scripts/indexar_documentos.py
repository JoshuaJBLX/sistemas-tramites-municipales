"""Indexa y fragmenta los documentos vigentes que estén pendientes.

Genera los embeddings con BGE-M3 local, o con la API de embeddings
(OpenAI/OpenRouter, si existe OPENAI_API_KEY) y los guarda en la columna
`embedding` de `documentos`. Después crea/actualiza los fragmentos de
`fragmentos_documento`, que es lo que consulta el RAG. Funciona tanto con
pgvector (columnas `vector`) como en servidores sin la extensión
(`double precision[]`).

Uso (desde la raíz del proyecto, con el entorno activo):
    python -m backend.scripts.indexar_documentos
"""

import asyncio
import os
import sys

from dotenv import load_dotenv

load_dotenv()

BACKEND_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '..')
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')))

from application.services.ServicioChunking import ServicioChunking
from application.use_cases.IndexarDocumentos import IndexarDocumentos
from application.use_cases.ProcesarDocumento import ProcesarDocumento
from infrastructure.adapters.embeddings.BGE_M3Adapter import BGE_M3Adapter
from infrastructure.adapters.embeddings.OpenAIEmbeddingsAdapter import (
    OpenAIEmbeddingsAdapter,
)
from infrastructure.adapters.rag.BusquedaVectorialAdapter import (
    BusquedaVectorialAdapter,
)
from infrastructure.repositories.Connection import Connection
from infrastructure.repositories.DocumentoRepositoryImpl import DocumentoRepositoryImpl
from infrastructure.repositories.FragmentoRepositoryImpl import FragmentoRepositoryImpl


async def indexar() -> None:
    connection = Connection()
    await connection.conectar()

    try:
        # Mismo switch que el container: API si hay OPENAI_API_KEY, sino BGE-M3 local
        if os.getenv('OPENAI_API_KEY'):
            generador = OpenAIEmbeddingsAdapter()
        else:
            generador = BGE_M3Adapter()

        if await connection.es_pgvector():
            print("[indexar] Columnas de embedding: 'vector'.")
        else:
            print('[indexar] Columnas de embedding: double precision[].')

        documento_repository = DocumentoRepositoryImpl(connection)
        fragmento_repository = FragmentoRepositoryImpl(connection)
        busqueda_semantica = BusquedaVectorialAdapter(connection, generador)
        procesar_documento = ProcesarDocumento(
            documento_repository,
            fragmento_repository,
            ServicioChunking(),
            busqueda_semantica,
        )
        resultado = await IndexarDocumentos(
            documento_repository, procesar_documento, busqueda_semantica
        ).ejecutar()

        print(
            f"[indexar] Revisados {resultado.documentos_revisados}, "
            f"indexados {resultado.documentos_indexados}, "
            f"fragmentados {resultado.documentos_fragmentados}."
        )
        for error in resultado.errores:
            print(f'  [error] {error}')
        print('[indexar] Indexación completada.')
    finally:
        await connection.desconectar()


if __name__ == '__main__':
    asyncio.run(indexar())
