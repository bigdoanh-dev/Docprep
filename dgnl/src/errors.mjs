export class InputError extends Error {
  constructor(issues) {
    super('JSON đầu vào DGNL chưa hợp lệ');
    this.name = 'InputError';
    this.issues = issues;
  }
}
