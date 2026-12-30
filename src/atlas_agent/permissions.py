from enum import Enum

from atlas_agent.tools.registry import Tool
from atlas_agent.workspace import Workspace


class Decision(Enum):
    ALLOW = "allow"
    ASK = "ask"
    DENY = "deny"


class PermissionMode(Enum):
    READ_ONLY = "read-only"
    DEFAULT = "default"
    ACCEPT_EDITS = "accept-edits"


class PermissionPolicy:
    def __init__(
        self,
        workspace: Workspace,
        mode: PermissionMode = PermissionMode.DEFAULT,
    ):
        self.workspace = workspace
        self.mode = mode

    def evaluate(self, tool: Tool, arguments: dict) -> Decision:
        """Determine whether a requested tool operation is authorized."""

        # Allow explicitly trusted computational tools.
        if tool.name in {"add", "get_current_time"}:
            return Decision.ALLOW

        if tool.name == "run_tests":
            if self.mode in {PermissionMode.DEFAULT, PermissionMode.ACCEPT_EDITS}:
                return Decision.ASK
            return Decision.DENY

        # Deny tools without an explicit permission policy.
        if tool.name not in {"read_file", "edit_file"}:
            return Decision.DENY

        # Require a valid filesystem path.
        path = arguments.get("path")
        if not isinstance(path, str) or not path:
            return Decision.DENY

        # Workspace restrictions apply across all permission modes.
        try:
            self.workspace.resolve_file(path)
        except (OSError, ValueError):
            return Decision.DENY

        # Allow validated workspace reads.
        if tool.name == "read_file":
            return Decision.ALLOW

        # Evaluate workspace edits according to the session mode.
        if self.mode is PermissionMode.READ_ONLY:
            return Decision.DENY
        if self.mode is PermissionMode.DEFAULT:
            return Decision.ASK
        if self.mode is PermissionMode.ACCEPT_EDITS:
            return Decision.ALLOW

        # Deny unsupported permission modes.
        return Decision.DENY
