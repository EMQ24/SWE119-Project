# Author: Fang Qu | Student ID: TODO - replace before submission.
"""Base interface that keeps all specialized agents interchangeable."""

from __future__ import annotations

from abc import ABC, abstractmethod

from expense_coder.contracts import AgentRequest, AgentResult, AgentRole
from expense_coder.mcp.client import WorkspaceMCPClient


class AgentExecutionError(RuntimeError):
    """Signals an agent failure that the orchestrator may safely retry."""


class Agent(ABC):
    """Defines the one method every collaborating agent must implement."""

    role: AgentRole

    @abstractmethod
    async def run(
        self,
        request: AgentRequest,
        tools: WorkspaceMCPClient,
    ) -> AgentResult:
        """Perform the agent's assigned role and return a structured result."""

