class InputError(ValueError):
    def __init__(self, issues: list[dict]):
        super().__init__("JSON đầu vào DGNL chưa hợp lệ")
        self.issues = issues
