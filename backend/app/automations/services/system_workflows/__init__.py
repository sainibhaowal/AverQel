"""Zero-config system workflows automatically provisioned when tools connect."""

from app.automations.services.system_workflows.definitions import (
    SYSTEM_WORKFLOW_TEMPLATES,
    SystemWorkflowTemplate,
    matching_system_templates,
)
from app.automations.services.system_workflows.provisioner import (
    provision_system_workflows_for_server,
    safe_provision_for_server,
)

__all__ = [
    "SYSTEM_WORKFLOW_TEMPLATES",
    "SystemWorkflowTemplate",
    "matching_system_templates",
    "provision_system_workflows_for_server",
    "safe_provision_for_server",
]
