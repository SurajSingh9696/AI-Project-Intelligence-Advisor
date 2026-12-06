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


class LLMConfigurationError(PipelineError):
    pass


class LLMProviderError(PipelineError):
    pass


class LLMAuthenticationError(LLMProviderError):
    pass


class LLMRateLimitError(LLMProviderError):
    pass


class LLMTimeoutError(LLMProviderError):
    pass


class LLMResponseError(LLMProviderError):
    pass


class AgentValidationError(PipelineError):
    pass


class AgentStorageError(PipelineError):
    pass


class DocumentationGenerationError(PipelineError):
    pass


class DocumentExportError(PipelineError):
    pass


class HealthScoringError(PipelineError):
    pass


class AssistantError(PipelineError):
    pass
