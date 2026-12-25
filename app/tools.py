from pydantic import BaseModel, Field, field_validator


class RunbookSearchInput(BaseModel):
    query: str = Field(min_length=3, max_length=500)
    category: str | None = Field(default=None, max_length=30)


class ServiceStatusInput(BaseModel):
    service: str = Field(min_length=2, max_length=50)

    @field_validator("service")
    @classmethod
    def normalize_service(cls, value):
        return value.strip().lower()


SERVICE_STATUS = {
    "vpn": {"status": "operational", "summary": "VPN gateways are responding normally."},
    "email": {"status": "operational", "summary": "Email services are responding normally."},
}


def get_service_status(service):
    validated = ServiceStatusInput.model_validate({"service": service})
    status = SERVICE_STATUS.get(validated.service)
    if not status:
        return {"service": validated.service, "status": "unknown", "summary": "No monitored status is configured."}
    return {"service": validated.service, **status}
