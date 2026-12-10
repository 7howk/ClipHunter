import { Link as LinkIcon } from 'lucide-react';
import { Link } from 'react-router';

import {
  STAGE_LABELS,
  STATUS_LABELS,
  isActiveStatus,
  useGetVideoStatusQuery,
} from '@/entities/video';
import { DeleteVideoButton } from '@/features/delete-video';
import type { VideoDto } from '@/shared/api';
import { routes } from '@/shared/config';
import { formatBytes, formatTimecode } from '@/shared/lib';

import styles from './ProjectPage.module.css';

const POLL_MS = 3000;

function hostOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, '');
  } catch {
    return url;
  }
}

/** Строка видео: название, источник, статус; пока идёт работа, — этап, при ошибке — её причина. */
export function VideoRow({ video }: { video: VideoDto }) {
  const active = isActiveStatus(video.status);
  const failed = video.status === 'import_failed' || video.status === 'failed';
  // Этап и причина ошибки приходят только из /status, а не из списка
  const { data: status } = useGetVideoStatusQuery(video.id, {
    skip: !active && !failed,
    pollingInterval: active ? POLL_MS : 0,
    skipPollingIfUnfocused: true,
    refetchOnMountOrArgChange: true,
  });

  const stage = active && status?.status === video.status ? status.stage : undefined;
  const statusText = stage
    ? `${STATUS_LABELS[video.status]}: ${STAGE_LABELS[stage].toLowerCase()}`
    : video.status === 'processing'
      ? `${STATUS_LABELS.processing}, в очереди`
      : STATUS_LABELS[video.status];
  const error = failed && status?.status === video.status ? status.error : undefined;

  const source = video.source_url ? hostOf(video.source_url) : video.original_filename;
  const meta = [
    source,
    video.file_size !== null && formatBytes(video.file_size),
    video.duration !== null && formatTimecode(video.duration),
  ].filter(Boolean);

  return (
    <li className={styles.row}>
      <Link to={routes.video(video.id)} className={styles.rowLink}>
        <span className={styles.rowTitle}>
          {video.source_url && <LinkIcon className={styles.rowIcon} aria-hidden="true" />}
          {video.title}
        </span>
        {meta.length > 0 && <span className={styles.rowMeta}>{meta.join(', ')}</span>}
      </Link>
      <div className={styles.rowStatus} data-state={failed ? 'failed' : undefined}>
        <span role="status">{statusText}</span>
        {error && <span className={styles.rowError}>{error}</span>}
      </div>
      <div className={styles.rowActions}>
        <DeleteVideoButton videoId={video.id} projectId={video.project_id} />
      </div>
    </li>
  );
}
