"""Workspace-bound filesystem tools."""

from atlas_agent.tools.registry import Tool, ToolRegistry
from atlas_agent.workspace import Workspace


def register_filesystem_tools(registry: ToolRegistry, workspace: Workspace) -> None:
    registry.register(
        Tool(
            name="read_file",
            description=(
                "Read an existing UTF-8 text file inside the authorized workspace."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                },
                "required": ["path"],
                "additionalProperties": False,
            },
            handler=lambda args: workspace.read_file(args["path"]),
            is_read_only=True,
        )
    )

    registry.register(
        Tool(
            name="edit_file",
            description=(
                "Replace exactly one occurrence of old_text "
                "with new_text in an existing workspace file."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "old_text": {
                        "type": "string",
                        "minLength": 1,
                    },
                    "new_text": {"type": "string"},
                },
                "required": ["path", "old_text", "new_text"],
                "additionalProperties": False,
            },
            handler=lambda args: workspace.edit_file(
                args["path"],
                args["old_text"],
                args["new_text"],
            ),
            is_edit=True,
        )
    )
