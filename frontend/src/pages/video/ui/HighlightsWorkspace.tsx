import { ChevronDown, ChevronUp, Play, Repeat } from 'lucide-react';
import { useEffect, useRef, useState, type SyntheticEvent } from 'react';
import { useSelector } from 'react-redux';

import { HighlightCard, HighlightTimeline } from '@/entities/highlight';
import { selectPreviewUrl, type LocalPreviewRootState } from '@/entities/video';
import { GenerateClipsBar, RequestedClipsList } from '@/features/generate-clips';
import {
  SelectHighlightToggle,
  selectSelectedHighlightIds,
  type HighlightSelectionRootState,
} from '@/features/select-highlights';
import type { HighlightDto, VideoDto } from '@/shared/api';
import { plural } from '@/shared/lib';
import { Button } from '@/shared/ui';

import { useVideoSource } from '../lib/useVideoSource';

import { VideoPlayer } from './VideoPlayer';

import styles from './HighlightsWorkspace.module.css';

type State = LocalPreviewRootState & HighlightSelectionRootState;

/** Сколько моментов видно в списке, пока он свёрнут. */
export const COLLAPSED_COUNT = 8;

interface HighlightsWorkspaceProps {
  video: VideoDto;
  highlights: readonly HighlightDto[];
  minScore: number;
}

export function HighlightsWorkspace({ video, highlights, minScore }: HighlightsWorkspaceProps) {
  const videoRef = useRef<HTMLVideoElement>(null);
  /** Конец отрезка, на котором плеер надо остановить; null — играть дальше. */
  const segmentEnd = useRef<number | null>(null);
  /** Начало момента, к которому перемотаем, как только плеер загрузит метаданные. */
  const pendingStart = useRef<number | null>(null);
  const ownSeek = useRef(false);
  const [activeId, setActiveId] = useState<string | null>(highlights[0]?.id ?? null);
  const [currentTime, setCurrentTime] = useState(0);
  const [expanded, setExpanded] = useState(false);
  const [scrollToId, setScrollToId] = useState<string | null>(null);

  const localUrl = useSelector((state: State) => selectPreviewUrl(state, video.id));
  const selectedIds = useSelector((state: State) => selectSelectedHighlightIds(state, video.id));
  const source = useVideoSource(video, localUrl);
  const playable = source.state.kind === 'ready';
  const duration = video.duration ?? Math.max(...highlights.map((item) => item.end_time), 1);

  const collapsible = highlights.length > COLLAPSED_COUNT;
  const visible = expanded || !collapsible ? highlights : highlights.slice(0, COLLAPSED_COUNT);
  const hidden = highlights.slice(COLLAPSED_COUNT);
  const hiddenSelected = hidden.filter((item) => selectedIds.includes(item.id)).length;

  // Карточка скрытого момента появляется после раскрытия списка, и только тогда к ней можно прокрутить
  useEffect(() => {
    if (!scrollToId) return;
    document.getElementById(cardId(scrollToId))?.scrollIntoView?.({ block: 'nearest' });
    // eslint-disable-next-line react-hooks/set-state-in-effect -- одноразовая прокрутка после рендера
    setScrollToId(null);
  }, [scrollToId, expanded]);

  const seekTo = (start: number, end: number | null) => {
    segmentEnd.current = end;
    const player = videoRef.current;
    if (!player || player.readyState < 1) {
      // Плеер ещё готовится: перемотаем в onLoadedMetadata
      pendingStart.current = start;
      return;
    }
    ownSeek.current = true;
    player.currentTime = start;
    void player.play().catch(() => undefined);
  };

  /** Перемотать на начало момента и играть дальше (до `end_time` — если нужен только момент). */
  const play = (highlight: HighlightDto, onlyMoment: boolean) => {
    setActiveId(highlight.id);
    seekTo(highlight.start_time, onlyMoment ? highlight.end_time : null);
  };

  const selectFromTimeline = (highlight: HighlightDto) => {
    if (!visible.some((item) => item.id === highlight.id)) setExpanded(true);
    setScrollToId(highlight.id);
    play(highlight, false);
  };

  const onLoadedMetadata = (event: SyntheticEvent<HTMLVideoElement>) => {
    if (pendingStart.current === null) return;
    ownSeek.current = true;
    event.currentTarget.currentTime = pendingStart.current;
    pendingStart.current = null;
    void event.currentTarget.play().catch(() => undefined);
  };

  const onTimeUpdate = (event: SyntheticEvent<HTMLVideoElement>) => {
    const player = event.currentTarget;
    setCurrentTime(player.currentTime);
    if (segmentEnd.current !== null && player.currentTime >= segmentEnd.current) {
      player.pause();
      segmentEnd.current = null;
    }
  };

  // Ручная перемотка отменяет остановку на конце момента
  const onSeeking = () => {
    if (!ownSeek.current) segmentEnd.current = null;
  };
  const onSeeked = () => {
    ownSeek.current = false;
  };

  const renderCard = (highlight: HighlightDto, index: number) => (
    <li key={highlight.id} id={cardId(highlight.id)}>
      <HighlightCard
        highlight={highlight}
        rank={index + 1}
        active={highlight.id === activeId}
        actions={
          <>
            <Button
              variant="secondary"
              size="sm"
              icon={<Play />}
              onClick={() => play(highlight, false)}
              disabled={!playable}
            >
              Смотреть
            </Button>
            <Button
              variant="secondary"
              size="sm"
              icon={<Repeat />}
              onClick={() => play(highlight, true)}
              disabled={!playable}
              title="Проиграть только этот отрезок и остановиться"
            >
              Проиграть момент
            </Button>
            <SelectHighlightToggle videoId={video.id} highlightId={highlight.id} />
          </>
        }
      />
    </li>
  );

  return (
    <div className={styles.workspace}>
      <div className={styles.viewer}>
        <div className={styles.sticky}>
          <VideoPlayer
            source={source.state}
            attempt={source.attempt}
            videoRef={videoRef}
            onError={source.reportError}
            onTimeUpdate={onTimeUpdate}
            onLoadedMetadata={onLoadedMetadata}
            onSeeking={onSeeking}
            onSeeked={onSeeked}
          />
          <HighlightTimeline
            duration={duration}
            highlights={highlights}
            activeId={activeId}
            currentTime={playable ? currentTime : undefined}
            onSelect={selectFromTimeline}
          />
          <p className={styles.legend}>
            {highlights.length} {plural(highlights.length, ['момент', 'момента', 'моментов'])} с
            оценкой от {minScore}. Нажмите на отрезок, чтобы посмотреть его
          </p>
        </div>
      </div>

      <div className={styles.side}>
        <ol className={styles.list} aria-label="Найденные моменты, лучшие сверху">
          {visible.map(renderCard)}
        </ol>

        {collapsible && (
          <div className={styles.more}>
            <Button
              variant="secondary"
              size="sm"
              icon={expanded ? <ChevronUp /> : <ChevronDown />}
              aria-expanded={expanded}
              onClick={() => setExpanded((value) => !value)}
            >
              {expanded ? 'Свернуть' : `Показать ещё ${hidden.length}`}
            </Button>
            {!expanded && hiddenSelected > 0 && (
              <p className={styles.moreHint}>Среди скрытых отмечено: {hiddenSelected}</p>
            )}
          </div>
        )}

        <div className={styles.bar}>
          <GenerateClipsBar
            videoId={video.id}
            selectedIds={selectedIds}
            total={highlights.length}
          />
        </div>

        <RequestedClipsList videoId={video.id} highlights={highlights} />
      </div>
    </div>
  );
}

const cardId = (highlightId: string) => `highlight-${highlightId}`;
