class OrcachiError(Exception):
    """Error con código estable para la API (`{"error": code}`) y su status HTTP."""

    def __init__(self, code: str, status: int, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.status = status
        self.detail = detail
