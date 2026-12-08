export interface FolderResource {
  id: string;
  path: string;
  size: number;
  type: string;
  sha256?: string;
  uploaded?: boolean;
}

export interface FolderManifest {
  id: string;
  name: string;
  entry_path: string;
  files: FolderResource[];
  capabilities?: { resource_batches?: boolean };
  output_format?: 'single_html';
  public_data?: boolean;
}

/** The decoder verifies all entries before this result can enter the memory pool. */
export type VerifiedFolderBatch = [string, Blob][];
