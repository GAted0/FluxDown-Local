export interface YtdlpResolveParams {
  url: string;
}

export interface YtdlpFormatDto {
  formatId: string;
  label: string;
  ext: string;
  url: string;
  audioUrl?: string;
  fileName?: string;
  totalBytes?: number;
  bandwidth: number;
  width: number;
  height: number;
  hasVideo: boolean;
  hasAudio: boolean;
  videoCodec?: string;
  audioCodec?: string;
}

export interface YtdlpResolveResponse {
  title: string;
  webpageUrl: string;
  formats: YtdlpFormatDto[];
  defaultIndex: number;
}

export interface YtdlpEnqueueParams {
  batchId: string;
  url: string;
  saveDir: string;
  queueId?: string;
  formatId?: string;
  startPaused?: boolean;
}

export interface YtdlpEnqueueResponse {
  taskId: string;
  formatId: string;
  label: string;
  url: string;
  audioUrl?: string;
  fileName: string;
}
