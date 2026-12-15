"""Errors with messages meant for the person running LearnForge."""


class LearnForgeError(Exception):
    """Base class. The command line prints these without a stack trace."""


class ConfigError(LearnForgeError):
    """A setting in .env is missing or invalid."""


class BriefError(LearnForgeError):
    """The YAML learning brief is missing or invalid."""


class AgentError(LearnForgeError):
    """Claude could not produce a usable result."""


class SpeechError(LearnForgeError):
    """ElevenLabs could not produce the audio."""


class ModuleError(LearnForgeError):
    """A module folder cannot be read or written."""
