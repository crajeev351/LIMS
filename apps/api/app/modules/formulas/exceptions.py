"""Custom exceptions for the Safe Formula AST Evaluation Engine."""


class FormulaEngineError(Exception):
    """Base exception for all formula engine and AST evaluator errors."""

    def __init__(self, message: str, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class FormulaSyntaxError(FormulaEngineError):
    """Raised when an expression has invalid mathematical or structural syntax."""


class FormulaSecurityError(FormulaEngineError):
    """Raised when an expression contains unauthorized or forbidden AST nodes, functions, or injection attempts."""


class FormulaEvaluationError(FormulaEngineError):
    """Raised when a mathematical runtime error occurs during expression evaluation (e.g. division by zero)."""


class FormulaMissingVariableError(FormulaEvaluationError):
    """Raised when an evaluation context is missing one or more required variables."""

    def __init__(self, missing_variables: list[str]) -> None:
        message = f"Missing required formula variables: {', '.join(sorted(missing_variables))}"
        super().__init__(message, details={"missing_variables": missing_variables})
        self.missing_variables = missing_variables
