import { uploadAttachment } from "@/api/dev-management";
import { createAttachmentUploadQueue } from "@/components/product-development/attachment-upload-queue";

const attachmentUploadQueue = createAttachmentUploadQueue({ upload: uploadAttachment });

export function useAttachmentUploadQueue() {
  return attachmentUploadQueue;
}
