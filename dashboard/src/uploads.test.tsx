import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { App } from './App';
import {
  FakeAthenaApi,
  fakeUploadDocumentDetail,
  fakeUploadsResponse,
} from './test/fakes';

describe('Uploaded document library', () => {
  it('uploads a file, inspects local analysis, searches citations and deletes with confirmation', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Files' }));

    expect(
      await screen.findByRole('heading', { name: 'Uploaded documents' }),
    ).toBeInTheDocument();
    await waitFor(() => expect(api.listUploads).toHaveBeenCalled());

    const file = new File(['Synthetic uploaded report text'], 'report.md', {
      type: 'text/markdown',
    });
    await user.upload(
      screen.getByLabelText('Choose document to upload'),
      file,
    );
    await waitFor(() =>
      expect(api.uploadDocument).toHaveBeenCalledWith(
        expect.objectContaining({ name: 'report.md' }),
      ),
    );

    await waitFor(() =>
      expect(api.getUpload).not.toHaveBeenCalled(),
    );
    const detail = await screen.findByRole('complementary', {
      name: 'Selected uploaded document',
    });
    expect(await within(detail).findByText('Local analysis')).toBeInTheDocument();
    expect(
      within(detail).getByText(/Local only · no content sent externally/),
    ).toBeInTheDocument();

    await user.type(
      screen.getByLabelText('Search uploaded document chunks'),
      'budget',
    );
    await user.click(screen.getByRole('button', { name: 'Search uploads' }));
    await waitFor(() =>
      expect(api.searchUploads).toHaveBeenCalledWith({ query: 'budget' }),
    );
    const resultCard = await screen.findByRole('article', {
      name: 'Upload search match: report.md',
    });
    expect(within(resultCard).getByText(/\[report\.md, Summary\]/)).toBeInTheDocument();

    const uploadCard = screen.getByRole('article', {
      name: 'Uploaded document: report.md',
    });
    await user.click(within(uploadCard).getByRole('button', { name: 'Delete upload' }));
    expect(api.deleteDocument).not.toHaveBeenCalled();
    expect(
      within(uploadCard).getByText(/permanently removes the stored original/),
    ).toBeInTheDocument();
    await user.click(
      within(uploadCard).getByRole('button', { name: 'Confirm delete upload' }),
    );
    await waitFor(() =>
      expect(api.deleteDocument).toHaveBeenCalledWith('upload-1', true),
    );
  });

  it('rejects unsupported files on the client and supports @name document mentions', async () => {
    const user = userEvent.setup({ applyAccept: false });
    const api = new FakeAthenaApi('live');
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Files' }));
    await screen.findByRole('heading', { name: 'Uploaded documents' });
    await waitFor(() => expect(api.listUploads).toHaveBeenCalled());

    const badFile = new File(['binary'], 'payload.docm', {
      type: 'application/vnd.ms-word.document.macroEnabled.12',
    });
    await user.upload(
      screen.getByLabelText('Choose document to upload'),
      badFile,
    );
    expect(
      await screen.findByText(/Macro-enabled files are not accepted/),
    ).toBeInTheDocument();
    expect(api.uploadDocument).not.toHaveBeenCalled();

    await user.click(within(nav).getByRole('button', { name: 'Chat' }));
    const textarea = await screen.findByLabelText('Message ATHENA');
    await user.type(textarea, '@rep');
    const option = await screen.findByRole('option', { name: /@report\.md/ });
    await user.click(option);
    expect((textarea as HTMLTextAreaElement).value).toBe('@report.md ');

    const referenced = await screen.findByRole('list', {
      name: 'Referenced uploaded documents',
    });
    expect(within(referenced).getByText('@report.md')).toBeInTheDocument();
    await user.click(
      within(referenced).getByRole('button', {
        name: 'Remove mention of report.md',
      }),
    );
    expect((textarea as HTMLTextAreaElement).value).toBe('');

    const uploadedDocument = {
      ...fakeUploadDocumentDetail,
      id: 'upload-2',
      display_name: 'weekly.md',
      status: 'processing' as const,
    };
    api.uploadDocument.mockResolvedValueOnce({
      document: uploadedDocument,
      deduplicated: false,
    });
    api.listUploads.mockResolvedValueOnce({
      ...fakeUploadsResponse,
      documents: [uploadedDocument],
      total: 1,
    });
    const chatFile = new File(['Another synthetic report'], 'weekly.md', {
      type: 'text/markdown',
    });
    await user.upload(
      screen.getByLabelText('Choose document to upload from chat'),
      chatFile,
    );
    await waitFor(() =>
      expect(api.uploadDocument).toHaveBeenCalledWith(
        expect.objectContaining({ name: 'weekly.md' }),
      ),
    );
    expect((textarea as HTMLTextAreaElement).value).toBe('@weekly.md ');
    const chatReferenced = await screen.findByRole('list', {
      name: 'Referenced uploaded documents',
    });
    expect(within(chatReferenced).getByText('@weekly.md')).toBeInTheDocument();
    expect(within(chatReferenced).getByText('Processing…')).toBeInTheDocument();
    expect(
      within(chatReferenced).queryByRole('option', { name: /@weekly\.md/ }),
    ).not.toBeInTheDocument();
  });
});
