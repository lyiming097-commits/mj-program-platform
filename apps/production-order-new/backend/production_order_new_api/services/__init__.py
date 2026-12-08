class DomainError(ValueError):
    def __init__(self, message, *, code="DOMAIN_ERROR", status=400):
        super().__init__(message)
        self.code = code
        self.status = status
