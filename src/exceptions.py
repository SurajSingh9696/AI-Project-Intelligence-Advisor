class PipelineError(Exception):
    pass


class ConfigurationError(PipelineError):
    pass


class UnsupportedFileTypeError(PipelineError):
    pass


class InvalidFileError(PipelineError):
    pass


class DocumentExtractionError(PipelineError):
    pass


class ChunkingError(PipelineError):
    pass


class EmbeddingError(PipelineError):
    pass


class VectorStoreError(PipelineError):
    pass


class RetrievalError(PipelineError):
    pass
