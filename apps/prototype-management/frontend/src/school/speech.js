import { apiUploadWithProgress } from '@/api';

export const transcribeAudio = (form, signal, projectId) => {
  const query = projectId ? `?${new URLSearchParams({ project: projectId })}` : '';
  return apiUploadWithProgress(
    `/api/prototype-management/${projectId ? 'internal-prototypes' : 'school'}/speech/transcriptions/${query}`, form,
    { signal, timeoutMs: 100000, attachmentTask: false },
  );
};
