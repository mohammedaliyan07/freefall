"""Freefall for Windows - a voice and screen agent for the desktop.

Talk, it clicks: push to talk, the screen is captured and sent to the model
provider you pick (any OpenAI-compatible or Anthropic-compatible endpoint,
or an offline Demo model), and the model's commands are executed through a
safety gate with Dry-run, Drive and Guide modes.

Self-contained: no brain server, no vendor SDKs - thin HTTP clients only.
"""

__version__ = "0.1.0"
APP_NAME = "Freefall for Windows"
ORG_NAME = "Freefall"
KEYRING_SERVICE = "freefall-win"
