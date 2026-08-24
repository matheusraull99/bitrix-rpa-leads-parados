"""Garante que o pacote da raiz seja importavel pelos testes."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
