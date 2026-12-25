import { useId, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import type {
  AggregateFunction,
  DocumentAnalysisResponse,
  DocumentAnalyzeInput,
  DocumentSummaryResponse,
  FileListResponse,
  FileRootsResponse,
  ProcessedDocument,
  ProcessedDocumentDetail,
  UploadChunkSearchInput,
  UploadChunkSearchResponse,
  UploadDocumentStatus,
  UploadLibraryUsage,
} from '../api/types';
import type { LoadStatus } from '../hooks/useAthenaApp';
import { fullTimestamp } from '../lib/time';
import {
  UPLOAD_ACCEPT,
  UPLOAD_ALLOWED_EXTENSIONS,
} from '../lib/uploadFormats';
import { InlineEmpty, InlineError, NoticeBanner } from './Feedback';
import {
  AlertIcon,
  CloseIcon,
  FilesIcon,
  RefreshIcon,
  ShieldIcon,
} from './Icons';

const AGGREGATE_FUNCTIONS: readonly AggregateFunction[] = [
  'count',
  'sum',
  'avg',
  'min',
  'max',
];

function uploadStatusInfo(status: UploadDocumentStatus): {
  label: string;
  className: string;
} {
  switch (status) {
    case 'ready':
      return { label: 'Ready', className: 'badge--ok' };
    case 'failed':
      return { label: 'Failed', className: 'badge--danger' };
    case 'needs_ocr':
      return { label: 'Needs OCR', className: 'badge--warning' };
    case 'processing':
      return { label: 'Processing', className: 'badge--warning' };
    case 'uploading':
    default:
      return { label: 'Uploading', className: 'badge--warning' };
  }
}

interface FilesPageProps {
  fileRoots: FileRootsResponse | null;
  fileRootsStatus: LoadStatus;
  fileRootsError: string | null;
  selectedRootId: string;
  relativePath: string;
  directory: FileListResponse | null;
  directoryStatus: LoadStatus;
  directoryError: string | null;
  actionError: string | null;
  isProcessingFile: boolean;
  documents: ProcessedDocument[];
  documentTotal: number;
  documentsStatus: LoadStatus;
  documentsError: string | null;
  documentsRootFilter: string;
  selectedDocument: ProcessedDocumentDetail | null;
  documentDetailStatus: LoadStatus;
  documentDetailError: string | null;
  documentSearchResult: {
    query: string;
    count: number;
    total_matches: number;
    results: Array<{
      document_id: string;
      display_name: string;
      relative_path: string;
      root_id: string;
      extension: string;
      snippet: string;
      offset: number;
      score: number;
      matched_terms: string[];
      created_at: string | null;
    }>;
  } | null;
  isSearchingDocuments: boolean;
  documentAnalysis: DocumentAnalysisResponse | null;
  isAnalyzingDocument: boolean;
  documentSummary: DocumentSummaryResponse | null;
  isSummarizingDocument: boolean;
  isDeletingDocumentId: string | null;
  uploads: ProcessedDocument[];
  uploadTotal: number;
  uploadsStatus: LoadStatus;
  uploadsError: string | null;
  uploadLibrary: UploadLibraryUsage | null;
  isUploadingDocuments: boolean;
  uploadSearchResult: UploadChunkSearchResponse | null;
  isSearchingUploads: boolean;
  onRefreshUploads: () => void;
  onUploadDocument: (file: File) => Promise<unknown>;
  onSelectUpload: (documentId: string) => Promise<void> | void;
  onSearchUploads: (input: UploadChunkSearchInput) => Promise<unknown>;
  onClearUploadSearch: () => void;
  onClearActionError: () => void;
  onRefreshRoots: () => void;
  onRefreshDirectory: () => void;
  onSelectRoot: (rootId: string) => void;
  onOpenDirectory: (relativePath: string) => void;
  onRefreshDocuments: () => void;
  onDocumentsRootFilterChange: (rootId: string) => void;
  onProcessFile: (input: {
    root_id: string;
    relative_path: string;
  }) => Promise<ProcessedDocument | null>;
  onSelectDocument: (documentId: string) => Promise<void> | void;
  onClearSelectedDocument: () => void;
  onSearchDocuments: (input: {
    query: string;
    document_ids?: string[] | null;
    limit?: number;
  }) => Promise<unknown>;
  onClearDocumentSearch: () => void;
  onAnalyzeDocument: (input: DocumentAnalyzeInput) => Promise<unknown>;
  onSummarizeDocument: (input: {
    document_id: string;
    mode?: 'local' | 'external';
    focus?: string | null;
    confirm_external?: boolean;
    max_sentences?: number;
  }) => Promise<unknown>;
  onDeleteDocument: (documentId: string) => Promise<boolean>;
}

function formatBytes(value: number): string {
  if (!Number.isFinite(value) || value < 0) {
    return 'unknown size';
  }
  if (value < 1024) {
    return `${value} B`;
  }
  if (value < 1024 * 1024) {
    return `${(value / 1024).toFixed(1)} KB`;
  }
  return `${(value / (1024 * 1024)).toFixed(1)} MB`;
}

function AnalysisResult({ analysis }: { analysis: DocumentAnalysisResponse }) {
  return (
    <div className="p6-text-block">
      <h4>
        {analysis.operation === 'preview'
          ? 'Table preview'
          : analysis.operation === 'describe'
            ? 'Column descriptions'
            : 'Aggregate result'}
      </h4>
      <p className="memory-form-hint">
        {analysis.table_name} · {analysis.row_count} rows ·{' '}
        {analysis.column_count} columns
        {analysis.table_truncated ? ' · table truncated' : ''}
      </p>
      {analysis.operation === 'preview' && (
        <>
          <div className="p6-table-wrap">
            <table className="p6-table">
              <thead>
                <tr>
                  {analysis.columns.map((column) => (
                    <th key={column} scope="col">
                      {column}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {analysis.rows.map((row, rowIndex) => (
                  <tr key={rowIndex}>
                    {analysis.columns.map((column, columnIndex) => (
                      <td key={`${rowIndex}-${column}`}>
                        {row[columnIndex] ?? ''}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="memory-form-hint">
            Showing {analysis.returned_rows} row(s).
          </p>
        </>
      )}
      {analysis.operation === 'describe' && (
        <div className="p6-table-wrap">
          <table className="p6-table">
            <thead>
              <tr>
                <th scope="col">Column</th>
                <th scope="col">Type</th>
                <th scope="col">Non-empty</th>
                <th scope="col">Empty</th>
                <th scope="col">Unique</th>
                <th scope="col">Top values</th>
                <th scope="col">Min</th>
                <th scope="col">Max</th>
                <th scope="col">Mean</th>
              </tr>
            </thead>
            <tbody>
              {analysis.descriptions.map((item) => (
                <tr key={item.name}>
                  <td>{item.name}</td>
                  <td>{item.inferred_type}</td>
                  <td>{item.non_empty}</td>
                  <td>{item.empty}</td>
                  <td>{item.unique_count}</td>
                  <td>
                    {item.top_values.length > 0
                      ? item.top_values
                          .map((entry) => `${entry.value} (${entry.count})`)
                          .join(', ')
                      : '—'}
                  </td>
                  <td>{item.min === null ? '—' : String(item.min)}</td>
                  <td>{item.max === null ? '—' : String(item.max)}</td>
                  <td>
                    {item.mean === null
                      ? '—'
                      : item.mean.toFixed(2)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {analysis.operation === 'aggregate' && (
        <>
          <p className="memory-form-hint">
            Function: {analysis.function}
            {analysis.column ? ` on ${analysis.column}` : ''}
            {analysis.group_by ? ` grouped by ${analysis.group_by}` : ''} ·{' '}
            {analysis.rows_considered} row(s) considered
            {analysis.filter
              ? ` · filter ${analysis.filter.column} = ${analysis.filter.value}`
              : ''}
          </p>
          <div className="p6-table-wrap">
            <table className="p6-table">
              <thead>
                <tr>
                  <th scope="col">Group</th>
                  <th scope="col">Value</th>
                  <th scope="col">Rows</th>
                  <th scope="col">Skipped non-numeric</th>
                </tr>
              </thead>
              <tbody>
                {analysis.groups.map((group, index) => (
                  <tr key={`${group.group ?? 'all'}-${index}`}>
                    <td>{group.group ?? 'All rows'}</td>
                    <td>{group.value === null ? '—' : group.value}</td>
                    <td>{group.row_count}</td>
                    <td>{group.skipped_non_numeric}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}

export function FilesPage({
  fileRoots,
  fileRootsStatus,
  fileRootsError,
  selectedRootId,
  relativePath,
  directory,
  directoryStatus,
  directoryError,
  actionError,
  isProcessingFile,
  documents,
  documentTotal,
  documentsStatus,
  documentsError,
  documentsRootFilter,
  selectedDocument,
  documentDetailStatus,
  documentDetailError,
  documentSearchResult,
  isSearchingDocuments,
  documentAnalysis,
  isAnalyzingDocument,
  documentSummary,
  isSummarizingDocument,
  isDeletingDocumentId,
  uploads,
  uploadTotal,
  uploadsStatus,
  uploadsError,
  uploadLibrary,
  isUploadingDocuments,
  uploadSearchResult,
  isSearchingUploads,
  onRefreshUploads,
  onUploadDocument,
  onSelectUpload,
  onSearchUploads,
  onClearUploadSearch,
  onClearActionError,
  onRefreshRoots,
  onRefreshDirectory,
  onSelectRoot,
  onOpenDirectory,
  onRefreshDocuments,
  onDocumentsRootFilterChange,
  onProcessFile,
  onSelectDocument,
  onClearSelectedDocument,
  onSearchDocuments,
  onClearDocumentSearch,
  onAnalyzeDocument,
  onSummarizeDocument,
  onDeleteDocument,
}: FilesPageProps) {
  const searchId = useId();
  const uploadSearchId = useId();
  const uploadInputId = useId();
  const uploadInputRef = useRef<HTMLInputElement | null>(null);
  const previewLimitId = useId();
  const summaryFocusId = useId();
  const maxSentencesId = useId();
  const [searchQuery, setSearchQuery] = useState('');
  const [searchError, setSearchError] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [previewLimit, setPreviewLimit] = useState('10');
  const [tableIndex, setTableIndex] = useState(0);
  const [aggFunction, setAggFunction] = useState<AggregateFunction>('sum');
  const [aggColumn, setAggColumn] = useState('');
  const [aggGroupBy, setAggGroupBy] = useState('');
  const [aggFilterColumn, setAggFilterColumn] = useState('');
  const [aggFilterValue, setAggFilterValue] = useState('');
  const [aggError, setAggError] = useState<string | null>(null);
  const [summaryFocus, setSummaryFocus] = useState('');
  const [maxSentences, setMaxSentences] = useState('5');
  const [externalConsent, setExternalConsent] = useState(false);
  const [summaryError, setSummaryError] = useState<string | null>(null);
  const [uploadSearchQuery, setUploadSearchQuery] = useState('');
  const [uploadSearchError, setUploadSearchError] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [isDraggingUpload, setIsDraggingUpload] = useState(false);

  const resetDetailControls = () => {
    setTableIndex(0);
    setAggColumn('');
    setAggGroupBy('');
    setAggFilterColumn('');
    setAggFilterValue('');
    setAggError(null);
    setSummaryFocus('');
    setExternalConsent(false);
    setSummaryError(null);
  };

  const openDocument = (documentId: string) => {
    resetDetailControls();
    void onSelectDocument(documentId);
  };

  const openUpload = (documentId: string) => {
    resetDetailControls();
    void onSelectUpload(documentId);
  };

  const handleUploadFile = async (file: File | undefined) => {
    if (!file) {
      return;
    }
    const dot = file.name.lastIndexOf('.');
    const extension = dot > 0 ? file.name.slice(dot).toLowerCase() : '';
    if (!UPLOAD_ALLOWED_EXTENSIONS.has(extension)) {
      setUploadError(
        'Unsupported file type. Upload PDF, DOCX, Markdown, TXT/log, CSV/TSV, XLSX, PPTX or IPYNB files. Macro-enabled files are not accepted.',
      );
      return;
    }
    if (uploadLibrary && file.size > uploadLibrary.max_file_bytes) {
      setUploadError(
        `File is too large. Maximum size is ${formatBytes(
          uploadLibrary.max_file_bytes,
        )}.`,
      );
      return;
    }
    setUploadError(null);
    await onUploadDocument(file);
  };

  const handleUploadSearch = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const cleaned = uploadSearchQuery.trim();
    if (!cleaned) {
      setUploadSearchError('Enter text to search uploaded documents.');
      return;
    }
    setUploadSearchError(null);
    await onSearchUploads({ query: cleaned });
  };

  const selectedTable =
    selectedDocument && selectedDocument.tables.length > 0
      ? selectedDocument.tables[Math.min(tableIndex, selectedDocument.tables.length - 1)]
      : null;
  const columns = selectedTable?.columns ?? [];

  const pathSegments = relativePath ? relativePath.split('/') : [];

  const handleSearch = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const cleaned = searchQuery.trim();
    if (!cleaned) {
      setSearchError('Enter text to search processed documents.');
      return;
    }
    setSearchError(null);
    await onSearchDocuments({ query: cleaned });
  };

  const runPreview = async () => {
    if (!selectedDocument) {
      return;
    }
    const limit = Number(previewLimit);
    if (!Number.isInteger(limit) || limit < 1 || limit > 100) {
      setAggError('Preview limit must be a whole number from 1 to 100.');
      return;
    }
    setAggError(null);
    await onAnalyzeDocument({
      document_id: selectedDocument.id,
      table_index: tableIndex,
      operation: 'preview',
      limit,
    });
  };

  const runDescribe = async () => {
    if (!selectedDocument) {
      return;
    }
    setAggError(null);
    await onAnalyzeDocument({
      document_id: selectedDocument.id,
      table_index: tableIndex,
      operation: 'describe',
    });
  };

  const runAggregate = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selectedDocument) {
      return;
    }
    if (aggFunction !== 'count' && !aggColumn) {
      setAggError(`Choose a column for the ${aggFunction} function.`);
      return;
    }
    if (Boolean(aggFilterColumn) !== Boolean(aggFilterValue.trim())) {
      setAggError(
        'Filter column and filter value must be provided together.',
      );
      return;
    }
    setAggError(null);
    await onAnalyzeDocument({
      document_id: selectedDocument.id,
      table_index: tableIndex,
      operation: 'aggregate',
      function: aggFunction,
      column: aggColumn || null,
      group_by: aggGroupBy || null,
      filter_column: aggFilterColumn || null,
      filter_value: aggFilterColumn ? aggFilterValue.trim() : null,
    });
  };

  const runSummary = async (mode: 'local' | 'external') => {
    if (!selectedDocument) {
      return;
    }
    if (mode === 'external' && !externalConsent) {
      setSummaryError(
        'Confirm external processing before sending document text to the model provider.',
      );
      return;
    }
    const parsedMax = Number(maxSentences);
    if (
      !Number.isInteger(parsedMax) ||
      parsedMax < 1 ||
      parsedMax > 20
    ) {
      setSummaryError('Max sentences must be a whole number from 1 to 20.');
      return;
    }
    setSummaryError(null);
    await onSummarizeDocument({
      document_id: selectedDocument.id,
      mode,
      focus: summaryFocus.trim() ? summaryFocus.trim() : null,
      confirm_external: mode === 'external' ? true : undefined,
      max_sentences: parsedMax,
    });
  };

  const renderSelectedDocumentDetail = () => {
    if (!selectedDocument) {
      return null;
    }
    return (
              <aside
                className="p6-detail"
                aria-label={
                  selectedDocument.source === 'upload'
                    ? 'Selected uploaded document'
                    : 'Selected processed document'
                }
              >
                <header className="p6-card-head">
                  <div>
                    <p className="eyebrow">
                      {selectedDocument.source === 'upload'
                        ? 'Uploaded document'
                        : 'Processed document'}
                    </p>
                    <h3>{selectedDocument.display_name}</h3>
                  </div>
                  <button
                    type="button"
                    className="icon-button icon-button--small"
                    onClick={onClearSelectedDocument}
                    aria-label="Close document detail"
                  >
                    <CloseIcon size={16} />
                  </button>
                </header>

                {documentDetailStatus === 'loading' && (
                  <p className="p6-inline-note" role="status">
                    Loading document detail…
                  </p>
                )}
                {documentDetailStatus === 'error' && (
                  <InlineError
                    title="Could not load document detail"
                    message={documentDetailError ?? 'Try again in a moment.'}
                    onRetry={() =>
                      void (selectedDocument.source === 'upload'
                        ? onSelectUpload(selectedDocument.id)
                        : onSelectDocument(selectedDocument.id))
                    }
                  />
                )}

                <dl className="p6-facts">
                  <div>
                    <dt>
                      {selectedDocument.source === 'upload'
                        ? 'Stored original'
                        : 'Relative path'}
                    </dt>
                    <dd>
                      {selectedDocument.source === 'upload'
                        ? 'Managed library (read-only)'
                        : selectedDocument.relative_path}
                    </dd>
                  </div>
                  <div>
                    <dt>Media type</dt>
                    <dd>{selectedDocument.media_type}</dd>
                  </div>
                  <div>
                    <dt>Size</dt>
                    <dd>{formatBytes(selectedDocument.size_bytes)}</dd>
                  </div>
                  <div>
                    <dt>Words / chars</dt>
                    <dd>
                      {selectedDocument.word_count} /{' '}
                      {selectedDocument.char_count}
                    </dd>
                  </div>
                  <div>
                    <dt>
                      {selectedDocument.source === 'upload'
                        ? 'Status'
                        : 'Root available'}
                    </dt>
                    <dd>
                      {selectedDocument.source === 'upload'
                        ? uploadStatusInfo(
                            selectedDocument.status as UploadDocumentStatus,
                          ).label
                        : selectedDocument.root_available
                          ? 'Yes'
                          : 'No'}
                    </dd>
                  </div>
                  {selectedDocument.source === 'upload' && (
                    <div>
                      <dt>Indexed chunks</dt>
                      <dd>
                        {selectedDocument.chunk_count ??
                          selectedDocument.chunks?.length ??
                          0}
                      </dd>
                    </div>
                  )}
                </dl>

                {selectedDocument.warnings.length > 0 && (
                  <p className="p6-inline-note">
                    Warnings: {selectedDocument.warnings.join(', ')}
                  </p>
                )}

                {selectedDocument.status === 'needs_ocr' && (
                  <NoticeBanner
                    tone="warning"
                    title="This PDF needs OCR"
                    message="No selectable text layer was found. The original is stored safely, but local search and summaries are unavailable until an OCR build is supplied."
                    icon={<AlertIcon size={18} />}
                  />
                )}

                {selectedDocument.status === 'failed' && (
                  <NoticeBanner
                    tone="warning"
                    title="Local processing failed"
                    message={
                      selectedDocument.error_message ??
                      'The uploaded file could not be parsed. Check the format and try again.'
                    }
                    icon={<AlertIcon size={18} />}
                  />
                )}

                {selectedDocument.analysis && (
                  <div className="p6-text-block">
                    <h4>Local analysis</h4>
                    <p className="memory-form-hint">
                      Local only · no content sent externally
                      {selectedDocument.analysis.language
                        ? ` · language ${selectedDocument.analysis.language}`
                        : ''}
                      {selectedDocument.analysis.page_count
                        ? ` · ${selectedDocument.analysis.page_count} page(s)`
                        : ''}
                      {selectedDocument.analysis.duplicate
                        ? ' · duplicate of an existing upload'
                        : ''}
                    </p>
                    {selectedDocument.analysis.local_summary && (
                      <p className="p6-answer">
                        {selectedDocument.analysis.local_summary}
                      </p>
                    )}
                    {selectedDocument.analysis.key_terms &&
                      selectedDocument.analysis.key_terms.length > 0 && (
                        <p className="memory-form-hint">
                          Key terms:{' '}
                          {selectedDocument.analysis.key_terms.join(', ')}
                        </p>
                      )}
                    {selectedDocument.analysis.outline &&
                      selectedDocument.analysis.outline.length > 0 && (
                        <div className="p6-mini-list">
                          <strong>Outline</strong>
                          <ul>
                            {selectedDocument.analysis.outline.map(
                              (item, index) => (
                                <li key={`${item}-${index}`}>{item}</li>
                              ),
                            )}
                          </ul>
                        </div>
                      )}
                  </div>
                )}

                {selectedDocument.chunks &&
                  selectedDocument.chunks.length > 0 && (
                    <div className="p6-text-block">
                      <h4>Locations and citations</h4>
                      <ul className="p6-mini-list">
                        {selectedDocument.chunks.slice(0, 12).map((chunk) => (
                          <li key={chunk.id}>
                            <code>{chunk.citation}</code>
                            {chunk.section ? ` — ${chunk.section}` : ''}
                          </li>
                        ))}
                      </ul>
                      {selectedDocument.chunks.length > 12 && (
                        <p className="memory-form-hint">
                          Showing 12 of {selectedDocument.chunks.length} chunks.
                        </p>
                      )}
                    </div>
                  )}

                <div className="p6-text-block">
                  <h4>Extracted text</h4>
                  {selectedDocument.has_text ? (
                    <pre className="p6-pre">
                      {selectedDocument.extracted_text}
                    </pre>
                  ) : (
                    <p className="memory-form-hint">
                      No extracted text is available for this document.
                    </p>
                  )}
                </div>

                {selectedDocument.tables.length > 0 && (
                  <div className="p6-text-block">
                    <h4>Table analysis</h4>
                    <div className="p6-toolbar">
                      <label
                        className="memory-field p6-field--narrow"
                        htmlFor="table-select"
                      >
                        <span>Table</span>
                        <select
                          id="table-select"
                          className="intel-select"
                          value={tableIndex}
                          onChange={(event) =>
                            setTableIndex(Number(event.target.value))
                          }
                        >
                          {selectedDocument.tables.map((table, index) => (
                            <option key={`${table.name}-${index}`} value={index}>
                              {table.name || `Table ${index + 1}`} (
                              {table.row_count}×{table.column_count})
                            </option>
                          ))}
                        </select>
                      </label>
                    </div>

                    <div className="p6-card-actions">
                      <label
                        className="memory-field p6-field--tiny"
                        htmlFor={previewLimitId}
                      >
                        <span>Preview rows</span>
                        <input
                          id={previewLimitId}
                          className="memory-input"
                          type="number"
                          min="1"
                          max="100"
                          value={previewLimit}
                          onChange={(event) =>
                            setPreviewLimit(event.target.value)
                          }
                        />
                      </label>
                      <button
                        type="button"
                        className="button button--small"
                        onClick={() => void runPreview()}
                        disabled={isAnalyzingDocument}
                      >
                        Preview
                      </button>
                      <button
                        type="button"
                        className="button button--small"
                        onClick={() => void runDescribe()}
                        disabled={isAnalyzingDocument}
                      >
                        Describe columns
                      </button>
                    </div>

                    <form
                      className="memory-form"
                      onSubmit={(event) => void runAggregate(event)}
                    >
                      <div className="memory-form-grid p6-form-grid">
                        <label className="memory-field" htmlFor="agg-function">
                          <span>Function</span>
                          <select
                            id="agg-function"
                            className="intel-select"
                            value={aggFunction}
                            onChange={(event) =>
                              setAggFunction(
                                event.target.value as AggregateFunction,
                              )
                            }
                          >
                            {AGGREGATE_FUNCTIONS.map((option) => (
                              <option key={option} value={option}>
                                {option}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label className="memory-field" htmlFor="agg-column">
                          <span>Column</span>
                          <select
                            id="agg-column"
                            className="intel-select"
                            value={aggColumn}
                            onChange={(event) =>
                              setAggColumn(event.target.value)
                            }
                          >
                            <option value="">
                              {aggFunction === 'count'
                                ? 'All rows'
                                : 'Select column'}
                            </option>
                            {columns.map((column) => (
                              <option key={column} value={column}>
                                {column}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label className="memory-field" htmlFor="agg-group-by">
                          <span>Group by (optional)</span>
                          <select
                            id="agg-group-by"
                            className="intel-select"
                            value={aggGroupBy}
                            onChange={(event) =>
                              setAggGroupBy(event.target.value)
                            }
                          >
                            <option value="">No grouping</option>
                            {columns.map((column) => (
                              <option key={column} value={column}>
                                {column}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label
                          className="memory-field"
                          htmlFor="agg-filter-column"
                        >
                          <span>Filter column (optional)</span>
                          <select
                            id="agg-filter-column"
                            className="intel-select"
                            value={aggFilterColumn}
                            onChange={(event) =>
                              setAggFilterColumn(event.target.value)
                            }
                          >
                            <option value="">No filter</option>
                            {columns.map((column) => (
                              <option key={column} value={column}>
                                {column}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label
                          className="memory-field"
                          htmlFor="agg-filter-value"
                        >
                          <span>Filter value</span>
                          <input
                            id="agg-filter-value"
                            className="memory-input"
                            type="text"
                            value={aggFilterValue}
                            maxLength={200}
                            onChange={(event) =>
                              setAggFilterValue(event.target.value)
                            }
                            disabled={!aggFilterColumn}
                          />
                        </label>
                      </div>
                      {aggError && (
                        <p className="memory-form-error" role="alert">
                          {aggError}
                        </p>
                      )}
                      <div className="memory-form-actions">
                        <button
                          type="submit"
                          className="button button--small button--primary"
                          disabled={isAnalyzingDocument}
                        >
                          {isAnalyzingDocument
                            ? 'Analyzing…'
                            : 'Run aggregate'}
                        </button>
                      </div>
                    </form>

                    {documentAnalysis &&
                      documentAnalysis.document_id ===
                        selectedDocument.id && (
                        <AnalysisResult analysis={documentAnalysis} />
                      )}
                  </div>
                )}

                <div className="p6-text-block">
                  <h4>Document summary</h4>
                  <div className="memory-form-grid p6-form-grid">
                    <label className="memory-field" htmlFor={summaryFocusId}>
                      <span>Focus (optional)</span>
                      <input
                        id={summaryFocusId}
                        className="memory-input"
                        type="text"
                        value={summaryFocus}
                        maxLength={500}
                        placeholder="Synthetic example: time management tips"
                        onChange={(event) =>
                          setSummaryFocus(event.target.value)
                        }
                      />
                    </label>
                    <label className="memory-field" htmlFor={maxSentencesId}>
                      <span>Max sentences</span>
                      <input
                        id={maxSentencesId}
                        className="memory-input"
                        type="number"
                        min="1"
                        max="20"
                        value={maxSentences}
                        onChange={(event) =>
                          setMaxSentences(event.target.value)
                        }
                      />
                    </label>
                  </div>
                  <p className="memory-form-hint">
                    Local summaries run on this machine. External summaries send
                    extracted document text to the configured LLM provider only
                    after explicit confirmation below.
                  </p>
                  <div className="p6-card-actions">
                    <button
                      type="button"
                      className="button button--small button--primary"
                      onClick={() => void runSummary('local')}
                      disabled={isSummarizingDocument}
                    >
                      {isSummarizingDocument
                        ? 'Summarizing…'
                        : 'Summarize locally'}
                    </button>
                  </div>
                  <NoticeBanner
                    tone="warning"
                    title="External processing requires consent"
                    message="Confirming below sends extracted document text to the configured cloud model provider. Do not confirm for documents you do not want to share."
                    icon={<ShieldIcon size={18} />}
                  />
                  <label className="p6-checkbox">
                    <input
                      type="checkbox"
                      checked={externalConsent}
                      onChange={(event) =>
                        setExternalConsent(event.target.checked)
                      }
                    />
                    <span>
                      I confirm that extracted text from this document may be
                      sent to the configured external LLM provider.
                    </span>
                  </label>
                  <div className="p6-card-actions">
                    <button
                      type="button"
                      className="button button--small button--danger"
                      onClick={() => void runSummary('external')}
                      disabled={isSummarizingDocument || !externalConsent}
                    >
                      {isSummarizingDocument
                        ? 'Summarizing…'
                        : 'Summarize externally'}
                    </button>
                  </div>
                  {summaryError && (
                    <p className="memory-form-error" role="alert">
                      {summaryError}
                    </p>
                  )}

                  {documentSummary &&
                    documentSummary.document_id ===
                      selectedDocument.id && (
                      <article
                        className="p6-card"
                        aria-label="Document summary result"
                      >
                        <div className="p6-card-head">
                          <div>
                            <h4>Summary result</h4>
                            <p className="p6-card-meta">
                              {documentSummary.mode === 'external'
                                ? 'External summary'
                                : 'Local extractive summary'}
                            </p>
                          </div>
                          <div className="badge-row">
                            <span
                              className={`badge ${
                                documentSummary.external_processing
                                  ? 'badge--warning'
                                  : 'badge--ok'
                              }`}
                            >
                              {documentSummary.external_processing
                                ? 'External processing used'
                                : 'Local processing only'}
                            </span>
                            {documentSummary.truncated && (
                              <span className="badge badge--warning">
                                Truncated
                              </span>
                            )}
                          </div>
                        </div>
                        <p className="p6-answer">
                          {documentSummary.summary}
                        </p>
                        {documentSummary.key_points.length > 0 && (
                          <div className="p6-mini-list">
                            <strong>Key points</strong>
                            <ul>
                              {documentSummary.key_points.map((point, index) => (
                                <li key={`${point}-${index}`}>{point}</li>
                              ))}
                            </ul>
                          </div>
                        )}
                        <p className="memory-form-hint">
                          {documentSummary.mode === 'external'
                            ? `Sent ${documentSummary.sent_chars} of ${documentSummary.document_chars} character(s); consent confirmed: ${
                                documentSummary.consent_confirmed ? 'yes' : 'no'
                              }.`
                            : 'No text was sent to an external provider.'}
                        </p>
                        {documentSummary.attribution && (
                          <p className="memory-form-hint">
                            Model: {documentSummary.attribution.model_key ?? 'n/a'}{' '}
                            · Provider:{' '}
                            {documentSummary.attribution.provider_id ?? 'n/a'} ·
                            Fallback:{' '}
                            {documentSummary.attribution.fallback_used
                              ? 'yes'
                              : 'no'}
                          </p>
                        )}
                        {documentSummary.warnings &&
                          documentSummary.warnings.length > 0 && (
                            <p className="memory-form-hint">
                              Warnings: {documentSummary.warnings.join(', ')}
                            </p>
                          )}
                        {documentSummary.notice && (
                          <p className="p6-inline-note">
                            {documentSummary.notice}
                          </p>
                        )}
                      </article>
                    )}
                </div>
              </aside>
    );
  };

  return (
    <section
      className="intelligence-view content-page p6-page"
      aria-labelledby="files-heading"
    >
      <div className="intelligence-inner">
        <header className="intelligence-header">
          <div>
            <p className="eyebrow">Allowlisted file intelligence</p>
            <h1 id="files-heading">Files and documents</h1>
            <p className="intelligence-lede">
              Browse configured file roots, process supported files locally and
              analyze extracted text and tables. Original files are read-only and
              document content is never sent to an external model without your
              explicit confirmation.
            </p>
          </div>
          <div className="memory-header-actions">
            <button
              type="button"
              className="button button--small"
              onClick={onRefreshRoots}
            >
              <RefreshIcon size={14} />
              Refresh roots
            </button>
            <button
              type="button"
              className="button button--small"
              onClick={onRefreshDocuments}
            >
              <RefreshIcon size={14} />
              Refresh documents
            </button>
          </div>
        </header>

        {actionError && (
          <div className="intel-action-error" role="alert">
            <AlertIcon size={17} />
            <p>{actionError}</p>
            <button
              type="button"
              className="icon-button icon-button--small"
              onClick={onClearActionError}
              aria-label="Dismiss file action error"
            >
              <CloseIcon size={15} />
            </button>
          </div>
        )}

        <section className="intel-section" aria-labelledby="roots-heading">
          <header className="intel-section-head">
            <h2 id="roots-heading">Approved file roots</h2>
            <p>
              Only directories explicitly allowlisted on the backend are
              reachable. Paths are shown relative to each root.
            </p>
          </header>

          {fileRootsStatus === 'loading' && !fileRoots && (
            <div
              className="intelligence-loading"
              role="status"
              aria-label="Loading file roots"
            >
              <span className="skeleton intelligence-skeleton" />
              <span className="skeleton intelligence-skeleton intelligence-skeleton--short" />
            </div>
          )}

          {fileRootsStatus === 'error' && !fileRoots && (
            <InlineError
              title="Could not load file roots"
              message={fileRootsError ?? 'Try again in a moment.'}
              onRetry={onRefreshRoots}
            />
          )}

          {fileRoots && !fileRoots.enabled && (
            <InlineEmpty
              icon={<ShieldIcon size={20} />}
              title="File access is disabled"
              description={
                fileRoots.notice ??
                'No allowlisted file roots are configured. Add absolute directory paths to ATHENA_FILE_ALLOWED_ROOTS on the backend to enable local file processing.'
              }
            />
          )}

          {fileRoots && fileRoots.enabled && (
            <>
              {fileRoots.notice && (
                <p className="p6-inline-note" role="status">
                  {fileRoots.notice}
                </p>
              )}
              <div className="p6-root-grid" role="group" aria-label="File roots">
                {fileRoots.roots.map((root) => {
                  const active = root.id === selectedRootId;
                  return (
                    <button
                      key={root.id}
                      type="button"
                      className={`p6-root-button ${active ? 'is-active' : ''}`}
                      onClick={() => onSelectRoot(root.id)}
                      aria-pressed={active}
                      disabled={!root.available && active}
                    >
                      <strong>{root.label}</strong>
                      <span
                        className={`badge ${
                          root.available ? 'badge--ok' : 'badge--warning'
                        }`}
                      >
                        {root.available ? 'Available' : 'Unavailable'}
                      </span>
                    </button>
                  );
                })}
              </div>
              {fileRoots.roots.length === 0 && (
                <InlineEmpty
                  icon={<FilesIcon size={20} />}
                  title="No file roots configured"
                  description="Add an allowlisted directory on the backend to browse files."
                />
              )}
              <p className="memory-form-hint">
                Supported formats:{' '}
                {fileRoots.supported_formats
                  .map((item) => item.extension)
                  .join(', ')}
              </p>
            </>
          )}
        </section>

        {fileRoots?.enabled && selectedRootId && (
          <section
            className="intel-section"
            aria-labelledby="browser-heading"
          >
            <header className="intel-section-head">
              <h2 id="browser-heading">Browse files</h2>
              <p>
                Select a supported file to process it locally. Unsupported files
                are listed but cannot be processed.
              </p>
            </header>

            <div className="p6-toolbar">
              <nav className="p6-breadcrumbs" aria-label="Current directory">
                <button
                  type="button"
                  className="button button--small button--quiet"
                  onClick={() => onOpenDirectory('')}
                  disabled={!relativePath}
                >
                  Root
                </button>
                {pathSegments.map((segment, index) => {
                  const target = pathSegments.slice(0, index + 1).join('/');
                  const isLast = index === pathSegments.length - 1;
                  return (
                    <span key={target} className="p6-breadcrumb-segment">
                      <span aria-hidden="true">/</span>
                      <button
                        type="button"
                        className="button button--small button--quiet"
                        onClick={() => onOpenDirectory(target)}
                        disabled={isLast}
                      >
                        {segment}
                      </button>
                    </span>
                  );
                })}
              </nav>
              <button
                type="button"
                className="button button--small"
                onClick={onRefreshDirectory}
              >
                <RefreshIcon size={14} />
                Refresh folder
              </button>
            </div>

            {directoryStatus === 'loading' && (
              <div
                className="intelligence-loading"
                role="status"
                aria-label="Loading directory"
              >
                <span className="skeleton intelligence-skeleton" />
                <span className="skeleton intelligence-skeleton intelligence-skeleton--short" />
              </div>
            )}

            {directoryStatus === 'error' && (
              <InlineError
                title="Could not load this directory"
                message={directoryError ?? 'Try again in a moment.'}
                onRetry={onRefreshDirectory}
              />
            )}

            {directoryStatus === 'ready' &&
              directory &&
              directory.root_id === selectedRootId &&
              directory.relative_path === relativePath && (
                <>
                  {directory.entries.length === 0 && (
                    <InlineEmpty
                      icon={<FilesIcon size={20} />}
                      title="This folder is empty"
                      description="There are no files or subdirectories here."
                    />
                  )}
                  {directory.entries.length > 0 && (
                    <div className="p6-table-wrap">
                      <table className="p6-table">
                        <thead>
                          <tr>
                            <th scope="col">Name</th>
                            <th scope="col">Type</th>
                            <th scope="col">Size</th>
                            <th scope="col">State</th>
                            <th scope="col">Actions</th>
                          </tr>
                        </thead>
                        <tbody>
                          {directory.entries.map((entry) => (
                            <tr key={entry.relative_path}>
                              <td>
                                {entry.kind === 'directory' ? (
                                  <button
                                    type="button"
                                    className="p6-link-button"
                                    onClick={() =>
                                      onOpenDirectory(entry.relative_path)
                                    }
                                  >
                                    {entry.name}/
                                  </button>
                                ) : (
                                  <span>{entry.name}</span>
                                )}
                              </td>
                              <td>
                                {entry.kind === 'directory'
                                  ? 'Folder'
                                  : entry.extension || 'File'}
                              </td>
                              <td>
                                {entry.size_bytes === null ||
                                entry.size_bytes === undefined
                                  ? '—'
                                  : formatBytes(entry.size_bytes)}
                              </td>
                              <td>
                                {entry.kind === 'directory' ? (
                                  '—'
                                ) : entry.supported ? (
                                  <span className="badge badge--ok">
                                    Supported
                                  </span>
                                ) : (
                                  <span className="badge badge--warning">
                                    Unsupported type
                                  </span>
                                )}
                              </td>
                              <td>
                                {entry.kind === 'file' && (
                                  <>
                                    {entry.supported ? (
                                      <button
                                        type="button"
                                        className="button button--small button--primary"
                                        onClick={() =>
                                          void onProcessFile({
                                            root_id: selectedRootId,
                                            relative_path: entry.relative_path,
                                          })
                                        }
                                        disabled={isProcessingFile}
                                      >
                                        {isProcessingFile
                                          ? 'Processing…'
                                          : 'Process'}
                                      </button>
                                    ) : (
                                      <span className="memory-form-hint">
                                        Not supported
                                      </span>
                                    )}
                                  </>
                                )}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                  {directory.truncated && (
                    <p className="memory-form-hint">
                      This directory listing was truncated.
                    </p>
                  )}
                </>
              )}
          </section>
        )}

        <section
          className="intel-section"
          aria-labelledby="uploads-heading"
        >
          <header className="intel-section-head">
            <h2 id="uploads-heading">Uploaded documents</h2>
            <p>
              {uploadTotal}{' '}
              {uploadTotal === 1 ? 'document' : 'documents'} in your managed
              library. Files are validated, stored under opaque IDs and processed
              locally on this machine. Nothing is sent to an external model
              unless you explicitly confirm it.
            </p>
          </header>

          <div className="p6-toolbar">
            <div>
              {uploadLibrary && (
                <>
                  <p className="memory-form-hint">
                    Library: {formatBytes(uploadLibrary.used_bytes)} of{' '}
                    {formatBytes(uploadLibrary.quota_bytes)} used · max{' '}
                    {formatBytes(uploadLibrary.max_file_bytes)} per file
                  </p>
                  <div
                    className="p6-meter"
                    role="progressbar"
                    aria-label="Upload library usage"
                    aria-valuemin={0}
                    aria-valuemax={uploadLibrary.quota_bytes}
                    aria-valuenow={uploadLibrary.used_bytes}
                  >
                    <span
                      style={{
                        width: `${
                          uploadLibrary.quota_bytes > 0
                            ? Math.min(
                                100,
                                (uploadLibrary.used_bytes /
                                  uploadLibrary.quota_bytes) *
                                  100,
                              )
                            : 0
                        }%`,
                      }}
                    />
                  </div>
                </>
              )}
            </div>
            <button
              type="button"
              className="button button--small"
              onClick={onRefreshUploads}
            >
              <RefreshIcon size={14} />
              Refresh uploads
            </button>
          </div>

          <div
            className={`p6-upload-zone ${
              isDraggingUpload ? 'is-dragging' : ''
            }`}
            onDragOver={(event) => {
              event.preventDefault();
              setIsDraggingUpload(true);
            }}
            onDragLeave={(event) => {
              if (event.currentTarget === event.target) {
                setIsDraggingUpload(false);
              }
            }}
            onDrop={(event) => {
              event.preventDefault();
              setIsDraggingUpload(false);
              void handleUploadFile(event.dataTransfer.files[0]);
            }}
          >
            <FilesIcon size={22} />
            <div className="p6-upload-copy">
              <strong>Upload a document</strong>
              <p className="memory-form-hint">
                Drag and drop a file here, or choose one from this device.
                Supported: PDF, DOCX, Markdown, TXT/log, CSV/TSV, XLSX, PPTX and
                IPYNB. Macro-enabled files are rejected.
              </p>
            </div>
            <input
              ref={uploadInputRef}
              id={uploadInputId}
              className="p6-visually-hidden"
              type="file"
              accept={UPLOAD_ACCEPT}
              aria-label="Choose document to upload"
              onChange={(event) => {
                const file = event.target.files?.[0];
                void handleUploadFile(file);
                event.target.value = '';
              }}
              disabled={isUploadingDocuments}
            />
            <button
              type="button"
              className="button button--small button--primary"
              onClick={() => uploadInputRef.current?.click()}
              disabled={isUploadingDocuments}
            >
              {isUploadingDocuments ? 'Uploading…' : 'Choose file'}
            </button>
          </div>

          {uploadError && (
            <p className="memory-form-error" role="alert">
              {uploadError}
            </p>
          )}

          {uploads.some(
            (item) =>
              item.status === 'uploading' || item.status === 'processing',
          ) && (
            <p className="p6-inline-note" role="status">
              Local processing is running in the background. This list
              refreshes automatically.
            </p>
          )}

          <form
            className="memory-filters"
            onSubmit={(event) => void handleUploadSearch(event)}
          >
            <div className="memory-search-row">
              <label
                className="memory-field memory-field--search"
                htmlFor={uploadSearchId}
              >
                <span>Search uploaded document chunks</span>
                <input
                  id={uploadSearchId}
                  className="memory-input"
                  type="search"
                  value={uploadSearchQuery}
                  maxLength={500}
                  placeholder="Search locally indexed uploads"
                  onChange={(event) => setUploadSearchQuery(event.target.value)}
                />
              </label>
              <div className="memory-search-actions">
                <button
                  type="submit"
                  className="button button--small button--primary"
                  disabled={isSearchingUploads}
                >
                  {isSearchingUploads ? 'Searching…' : 'Search uploads'}
                </button>
                <button
                  type="button"
                  className="button button--small button--quiet"
                  onClick={() => {
                    setUploadSearchQuery('');
                    setUploadSearchError(null);
                    onClearUploadSearch();
                  }}
                >
                  Clear upload search
                </button>
              </div>
            </div>
            <p className="memory-form-hint">
              Search uses the local full-text index and returns chunk citations.
              No uploaded content leaves this machine.
            </p>
            {uploadSearchError && (
              <p className="memory-form-error" role="alert">
                {uploadSearchError}
              </p>
            )}
          </form>

          {uploadSearchResult && (
            <div className="p6-stack">
              <div className="p6-inline-note" role="status">
                {uploadSearchResult.count} matching{' '}
                {uploadSearchResult.count === 1 ? 'chunk' : 'chunks'} for “
                {uploadSearchResult.query}” (
                {uploadSearchResult.total_matches} total matches).
              </div>
              {uploadSearchResult.results.length === 0 && (
                <InlineEmpty
                  icon={<FilesIcon size={20} />}
                  title="No matching upload passages"
                  description="Try different words or upload and process more documents first."
                />
              )}
              {uploadSearchResult.results.length > 0 && (
                <div className="p6-list">
                  {uploadSearchResult.results.map((result, index) => (
                    <article
                      key={`${result.chunk_id}-${index}`}
                      className="p6-card"
                      aria-label={`Upload search match: ${result.display_name}`}
                    >
                      <div className="p6-card-head">
                        <div>
                          <h3>{result.display_name}</h3>
                          <p className="p6-card-meta">
                            {result.citation}
                            {result.section ? ` · ${result.section}` : ''}
                          </p>
                        </div>
                        <span className="badge">
                          Score {result.score.toFixed(2)}
                        </span>
                      </div>
                      <p className="p6-card-copy">{result.snippet}</p>
                      <p className="memory-form-hint">
                        Matched terms:{' '}
                        {result.matched_terms.length > 0
                          ? result.matched_terms.join(', ')
                          : '—'}
                      </p>
                      <div className="p6-card-actions">
                        <button
                          type="button"
                          className="button button--small"
                          onClick={() => openUpload(result.document_id)}
                        >
                          Open upload
                        </button>
                      </div>
                    </article>
                  ))}
                </div>
              )}
            </div>
          )}

          {uploadsStatus === 'loading' && uploads.length === 0 && (
            <div
              className="intelligence-loading"
              role="status"
              aria-label="Loading uploaded documents"
            >
              <span className="skeleton intelligence-skeleton" />
              <span className="skeleton intelligence-skeleton intelligence-skeleton--short" />
            </div>
          )}

          {uploadsStatus === 'error' && uploads.length === 0 && (
            <InlineError
              title="Could not load uploaded documents"
              message={uploadsError ?? 'Try again in a moment.'}
              onRetry={onRefreshUploads}
            />
          )}

          {uploadsStatus === 'error' &&
            uploads.length > 0 &&
            uploadsError && (
              <NoticeBanner
                tone="warning"
                title="Could not refresh uploaded documents"
                message={uploadsError}
                actionLabel="Retry"
                onAction={onRefreshUploads}
              />
            )}

          {uploadsStatus === 'ready' && uploads.length === 0 && (
            <InlineEmpty
              icon={<FilesIcon size={20} />}
              title="No uploaded documents yet"
              description="Upload a PDF, DOCX, Markdown, spreadsheet or presentation to start your private document library."
            />
          )}

          <div
            className={`p6-split ${
              selectedDocument?.source === 'upload'
                ? 'p6-split--with-detail'
                : ''
            }`}
          >
            <div className="p6-list">
              {uploads.map((upload) => {
                const isSelected = selectedDocument?.id === upload.id;
                const isDeleting = isDeletingDocumentId === upload.id;
                const statusInfo = uploadStatusInfo(
                  upload.status as UploadDocumentStatus,
                );
                return (
                  <article
                    key={upload.id}
                    className={`p6-card ${isSelected ? 'is-active' : ''}`}
                    aria-label={`Uploaded document: ${upload.display_name}`}
                  >
                    <div className="p6-card-head">
                      <div>
                        <h3>{upload.display_name}</h3>
                        <p className="p6-card-meta">
                          {upload.extension} · uploaded{' '}
                          {fullTimestamp(upload.created_at)}
                        </p>
                      </div>
                      <div className="badge-row">
                        <span className={`badge ${statusInfo.className}`}>
                          {statusInfo.label}
                        </span>
                        {upload.analysis?.duplicate && (
                          <span className="badge badge--warning">Duplicate</span>
                        )}
                        <span className="badge">
                          {upload.chunk_count ?? 0}{' '}
                          {upload.chunk_count === 1 ? 'chunk' : 'chunks'}
                        </span>
                      </div>
                    </div>
                    <div className="p6-card-meta">
                      <span>{formatBytes(upload.size_bytes)}</span>
                      <span>{upload.word_count} words</span>
                      <span>{upload.char_count} chars</span>
                    </div>
                    {upload.status === 'needs_ocr' && (
                      <p className="p6-inline-note" role="status">
                        Scanned PDF detected. OCR is not available, so text
                        search and summaries are disabled for this file.
                      </p>
                    )}
                    {upload.status === 'failed' && (
                      <p className="p6-inline-note" role="alert">
                        {upload.error_message ??
                          'Local processing failed for this upload.'}
                      </p>
                    )}
                    {upload.warnings.length > 0 && (
                      <p className="memory-form-hint">
                        Warnings: {upload.warnings.join(', ')}
                      </p>
                    )}
                    {confirmDeleteId === upload.id ? (
                      <div className="memory-confirm" role="alert">
                        <AlertIcon size={18} />
                        <div>
                          <h3>Delete uploaded document?</h3>
                          <p>
                            This permanently removes the stored original for “
                            {upload.display_name}”, along with its extracted
                            text, chunks and search index entries. Other files
                            are not changed.
                          </p>
                          <div className="memory-form-actions">
                            <button
                              type="button"
                              className="button button--small button--danger"
                              onClick={() => {
                                setConfirmDeleteId(null);
                                void onDeleteDocument(upload.id);
                              }}
                              disabled={isDeleting}
                            >
                              {isDeleting
                                ? 'Deleting…'
                                : 'Confirm delete upload'}
                            </button>
                            <button
                              type="button"
                              className="button button--small button--quiet"
                              onClick={() => setConfirmDeleteId(null)}
                              disabled={isDeleting}
                            >
                              Cancel
                            </button>
                          </div>
                        </div>
                      </div>
                    ) : (
                      <div className="p6-card-actions">
                        <button
                          type="button"
                          className="button button--small"
                          onClick={() => openUpload(upload.id)}
                        >
                          Inspect
                        </button>
                        <button
                          type="button"
                          className="button button--small button--danger"
                          onClick={() => setConfirmDeleteId(upload.id)}
                          disabled={isDeleting}
                        >
                          Delete upload
                        </button>
                      </div>
                    )}
                  </article>
                );
              })}
            </div>

            {selectedDocument?.source === 'upload' &&
              renderSelectedDocumentDetail()}
          </div>
        </section>

        <section
          className="intel-section"
          aria-labelledby="documents-heading"
        >
          <header className="intel-section-head">
            <h2 id="documents-heading">Processed documents</h2>
            <p>
              {documentTotal}{' '}
              {documentTotal === 1 ? 'document' : 'documents'} with locally
              extracted records. Deleting a record never modifies or removes the
              original file.
            </p>
          </header>

          <div className="p6-toolbar">
            <label
              className="memory-field p6-field--narrow"
              htmlFor="documents-root-filter"
            >
              <span>Root filter</span>
              <select
                id="documents-root-filter"
                className="intel-select"
                value={documentsRootFilter}
                onChange={(event) =>
                  onDocumentsRootFilterChange(event.target.value)
                }
              >
                <option value="">All roots</option>
                {(fileRoots?.roots ?? []).map((root) => (
                  <option key={root.id} value={root.id}>
                    {root.label}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              className="button button--small"
              onClick={onRefreshDocuments}
            >
              <RefreshIcon size={14} />
              Refresh
            </button>
          </div>

          <form
            className="memory-filters"
            onSubmit={(event) => void handleSearch(event)}
          >
            <div className="memory-search-row">
              <label
                className="memory-field memory-field--search"
                htmlFor={searchId}
              >
                <span>Search processed documents</span>
                <input
                  id={searchId}
                  className="memory-input"
                  type="search"
                  value={searchQuery}
                  maxLength={500}
                  placeholder="Search locally extracted text"
                  onChange={(event) => setSearchQuery(event.target.value)}
                />
              </label>
              <div className="memory-search-actions">
                <button
                  type="submit"
                  className="button button--small button--primary"
                  disabled={isSearchingDocuments}
                >
                  {isSearchingDocuments ? 'Searching…' : 'Search'}
                </button>
                <button
                  type="button"
                  className="button button--small button--quiet"
                  onClick={() => {
                    setSearchQuery('');
                    onClearDocumentSearch();
                  }}
                >
                  Clear search
                </button>
              </div>
            </div>
            <p className="memory-form-hint">
              Search runs only against locally extracted text. No document
              content leaves this machine.
            </p>
            {searchError && (
              <p className="memory-form-error" role="alert">
                {searchError}
              </p>
            )}
          </form>

          {documentSearchResult && (
            <div className="p6-stack">
              <div className="p6-inline-note" role="status">
                {documentSearchResult.count} matching{' '}
                {documentSearchResult.count === 1 ? 'passage' : 'passages'} for
                “{documentSearchResult.query}” (
                {documentSearchResult.total_matches} total matches).
              </div>
              {documentSearchResult.results.length === 0 && (
                <InlineEmpty
                  icon={<FilesIcon size={20} />}
                  title="No matching passages"
                  description="Try different words or process more documents first."
                />
              )}
              {documentSearchResult.results.length > 0 && (
                <div className="p6-list">
                  {documentSearchResult.results.map((result, index) => (
                    <article
                      key={`${result.document_id}-${result.offset}-${index}`}
                      className="p6-card"
                      aria-label={`Search match: ${result.display_name}`}
                    >
                      <div className="p6-card-head">
                        <div>
                          <h3>{result.display_name}</h3>
                          <p className="p6-card-meta">
                            {result.relative_path} · offset {result.offset}
                          </p>
                        </div>
                        <span className="badge">Score {result.score}</span>
                      </div>
                      <p className="p6-card-copy">{result.snippet}</p>
                      <p className="memory-form-hint">
                        Matched terms: {result.matched_terms.join(', ')}
                      </p>
                      <div className="p6-card-actions">
                        <button
                          type="button"
                          className="button button--small"
                          onClick={() => openDocument(result.document_id)}
                        >
                          Open document
                        </button>
                      </div>
                    </article>
                  ))}
                </div>
              )}
            </div>
          )}

          {documentsStatus === 'loading' && documents.length === 0 && (
            <div
              className="intelligence-loading"
              role="status"
              aria-label="Loading processed documents"
            >
              <span className="skeleton intelligence-skeleton" />
              <span className="skeleton intelligence-skeleton intelligence-skeleton--short" />
            </div>
          )}

          {documentsStatus === 'error' && documents.length === 0 && (
            <InlineError
              title="Could not load processed documents"
              message={documentsError ?? 'Try again in a moment.'}
              onRetry={onRefreshDocuments}
            />
          )}

          {documentsStatus === 'error' &&
            documents.length > 0 &&
            documentsError && (
              <NoticeBanner
                tone="warning"
                title="Could not refresh processed documents"
                message={documentsError}
                actionLabel="Retry"
                onAction={onRefreshDocuments}
              />
            )}

          {documentsStatus === 'ready' && documents.length === 0 && (
            <InlineEmpty
              icon={<FilesIcon size={20} />}
              title="No processed documents"
              description="Process a supported file from an approved root to analyze its text and tables."
            />
          )}

          <div
            className={`p6-split ${
              selectedDocument && selectedDocument.source !== 'upload'
                ? 'p6-split--with-detail'
                : ''
            }`}
          >
            <div className="p6-list">
              {documents.map((document) => {
                const isSelected = selectedDocument?.id === document.id;
                const isDeleting = isDeletingDocumentId === document.id;
                return (
                  <article
                    key={document.id}
                    className={`p6-card ${isSelected ? 'is-active' : ''}`}
                    aria-label={`Processed document: ${document.display_name}`}
                  >
                    <div className="p6-card-head">
                      <div>
                        <h3>{document.display_name}</h3>
                        <p className="p6-card-meta">
                          {document.relative_path} · {document.extension}
                        </p>
                      </div>
                      <div className="badge-row">
                        <span
                          className={`badge ${
                            document.status === 'processed'
                              ? 'badge--ok'
                              : 'badge--warning'
                          }`}
                        >
                          {document.status === 'processed'
                            ? 'Processed'
                            : 'Processed with warnings'}
                        </span>
                        {!document.root_available && (
                          <span className="badge badge--warning">
                            Root unavailable
                          </span>
                        )}
                        <span className="badge">
                          {document.table_count}{' '}
                          {document.table_count === 1 ? 'table' : 'tables'}
                        </span>
                      </div>
                    </div>
                    <div className="p6-card-meta">
                      <span>{formatBytes(document.size_bytes)}</span>
                      <span>{document.word_count} words</span>
                      <span>{document.char_count} chars</span>
                      <span>
                        Source modified:{' '}
                        {document.source_modified_at
                          ? fullTimestamp(document.source_modified_at)
                          : 'unknown'}
                      </span>
                    </div>
                    {document.warnings.length > 0 && (
                      <p className="memory-form-hint">
                        Warnings: {document.warnings.join(', ')}
                      </p>
                    )}
                    {confirmDeleteId === document.id ? (
                      <div className="memory-confirm" role="alert">
                        <AlertIcon size={18} />
                        <div>
                          <h3>Delete processed record?</h3>
                          <p>
                            This removes only the stored processed record for “
                            {document.display_name}”. The original file is never
                            modified or deleted.
                          </p>
                          <div className="memory-form-actions">
                            <button
                              type="button"
                              className="button button--small button--danger"
                              onClick={() => {
                                setConfirmDeleteId(null);
                                void onDeleteDocument(document.id);
                              }}
                              disabled={isDeleting}
                            >
                              {isDeleting
                                ? 'Deleting…'
                                : 'Confirm delete record'}
                            </button>
                            <button
                              type="button"
                              className="button button--small button--quiet"
                              onClick={() => setConfirmDeleteId(null)}
                              disabled={isDeleting}
                            >
                              Cancel
                            </button>
                          </div>
                        </div>
                      </div>
                    ) : (
                      <div className="p6-card-actions">
                        <button
                          type="button"
                          className="button button--small"
                          onClick={() => openDocument(document.id)}
                        >
                          Inspect
                        </button>
                        <button
                          type="button"
                          className="button button--small button--danger"
                          onClick={() => setConfirmDeleteId(document.id)}
                          disabled={isDeleting}
                        >
                          Delete record
                        </button>
                      </div>
                    )}
                  </article>
                );
              })}
            </div>

            {selectedDocument &&
              selectedDocument.source !== 'upload' &&
              renderSelectedDocumentDetail()}
          </div>
        </section>
      </div>
    </section>
  );
}
