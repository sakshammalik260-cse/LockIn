class ConfigurationError(RuntimeError):
    """Invalid configuration, with no input values in the public message."""


class DependencyUnavailable(RuntimeError):
    """A dependency failed; never include its connection details."""
