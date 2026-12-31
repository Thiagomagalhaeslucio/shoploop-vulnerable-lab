"""Ambientes de prática disponíveis para os laboratórios."""
from .base import ActionError, Environment
from .bench import BenchEnvironment
from .chat import ChatEnvironment
from .code import CodeEnvironment
from .evidence import EvidenceEnvironment
from .firewall import FirewallEnvironment
from .packets import PacketEnvironment
from .policy import PolicyEnvironment
from .siem import SiemEnvironment
from .terminal import TerminalEnvironment
from .triage import TriageEnvironment
from .web import WebEnvironment

ENVIRONMENTS = {
    "web": WebEnvironment(), "terminal": TerminalEnvironment(), "siem": SiemEnvironment(), "pacotes": PacketEnvironment(),
    "codigo": CodeEnvironment(), "firewall": FirewallEnvironment(), "triagem": TriageEnvironment(), "evidencia": EvidenceEnvironment(),
    "bancada": BenchEnvironment(), "assistente": ChatEnvironment(), "politica": PolicyEnvironment(),
}

__all__ = ["ENVIRONMENTS", "ActionError", "Environment"]
