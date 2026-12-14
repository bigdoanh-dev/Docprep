// Deterministic minimisation, not complete PII recognition. Keep in step with backend/app/privacy.py,
// which applies the same rules again when the text is accepted. Medical numbers must pass unchanged:
// a dose "300.000-1000.000 đơn vị" or a section "4.1.2.1" is not a phone number or an address.
export function minimiseText(text: string): string {
  return text
    .replace(/\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b/gi, "[REDACTED]")
    .replace(/(?<![\w.,])(?:\+?84|0)[ .-]?(?:[35789](?:[ .-]?\d){8}|2(?:[ .-]?\d){9})(?!\w|[.,]\d)/g, "[REDACTED]")
    .replace(/\b(?:\d{12}|\d{9})\b/g, "[REDACTED]")
    .replace(/\b(?:at|rt)_[A-Za-z0-9_-]+\b/g, "[REDACTED]")
    .replace(/\bHV-[A-Za-z0-9-]+\b/gi, "[REDACTED]")
    .replace(/\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b/gi, "[REDACTED]")
    .replace(/Bearer\s+\S+/gi, "[REDACTED]");
}
