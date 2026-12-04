"""Caso de uso: IndexarDocumentos.

Reconstruye los embeddings y fragmentos que falten en la base documental.
Es idempotente y está pensado para ejecutarse tras restaurar un respaldo,
recrear la base de datos o desplegar en un servicio nuevo: los documentos
pueden existir (seeds) pero sin embedding ni fragmentos, y entonces el RAG
se queda sin contexto y responde con el fallback del catálogo.

Se procesa únicamente lo que falta:
- documentos vigentes con ``embedding IS NULL`` (marca ``indexado``), y
- documentos vigentes sin fragmentos (marca ``fragmentado``).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from application.use_cases.ProcesarDocumento import ProcesarDocumento
from domain.ports.BusquedaSemanticaPort import BusquedaSemanticaPort
from domain.ports.DocumentoRepository import DocumentoRepository
from domain.value_objects.EstadoDocumento import EstadoDocumento

# Tope de documentos revisados por ejecución (el catálogo documental real ronda
# las centenas; se evita traer una tabla gigante a memoria).
LIMITE_POR_DEFECTO = 500


@dataclass
class ResultadoIndexacion:
    """Resumen de una pasada de indexación."""

    documentos_revisados: int = 0
    documentos_indexados: int = 0
    documentos_fragmentados: int = 0
    errores: list[str] = field(default_factory=list)

    def como_dict(self) -> dict:
        return {
            'documentos_revisados': self.documentos_revisados,
            'documentos_indexados': self.documentos_indexados,
            'documentos_fragmentados': self.documentos_fragmentados,
            'errores': self.errores,
        }


class IndexarDocumentos:
    """Genera los embeddings y fragmentos pendientes de los documentos vigentes."""

    def __init__(
        self,
        documento_repository: DocumentoRepository,
        procesar_documento: ProcesarDocumento,
        busqueda_semantica: BusquedaSemanticaPort,
    ) -> None:
        self._documento_repository = documento_repository
        self._procesar_documento = procesar_documento
        self._busqueda_semantica = busqueda_semantica

    async def ejecutar(self, limite: int = LIMITE_POR_DEFECTO) -> ResultadoIndexacion:
        """Indexa y fragmenta lo que falte; devuelve cuántos documentos se tocaron."""
        resultado = ResultadoIndexacion()

        documentos = await self._documento_repository.listar(
            estado=EstadoDocumento.VIGENTE, limite=max(1, limite)
        )
        resultado.documentos_revisados = len(documentos)

        for documento in documentos:
            if documento.esta_eliminado():
                continue

            try:
                if not documento.indexado:
                    # Embedding a nivel de documento: habilita la búsqueda
                    # vectorial de respaldo y que el panel admin lo marque como
                    # indexado. El texto replica el que usa scripts/indexar_documentos.py.
                    documento.embedding = await self._busqueda_semantica.generar_embedding(
                        f'{documento.titulo} - {documento.contenido}'
                    )
                    documento = await self._documento_repository.guardar(documento)
                    resultado.documentos_indexados += 1

                if not documento.fragmentado:
                    actualizado = await self._procesar_documento.ejecutar(documento.id)
                    if actualizado is not None and actualizado.fragmentado:
                        resultado.documentos_fragmentados += 1
            except Exception as error:  # noqa: BLE001 - un documento no debe frenar al resto
                resultado.errores.append(f'{documento.titulo}: {error}')

        return resultado
