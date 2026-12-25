export const UPLOAD_ACCEPT =
  '.pdf,.docx,.md,.markdown,.txt,.log,.csv,.tsv,.xlsx,.pptx,.ipynb';

export const UPLOAD_ALLOWED_EXTENSIONS = new Set(
  UPLOAD_ACCEPT.split(',').map((value) => value.trim()),
);
