'use client';

import React, { useState, useRef, useEffect, useCallback } from 'react';
import { Play, Pause, RotateCcw, RotateCw, Volume1, Volume2, VolumeX, Maximize, Minimize, LoaderCircle } from 'lucide-react';
import styles from './RecordingVideoPlayer.module.css';

interface RecordingVideoPlayerProps {
  src: string;
  contentType?: string;
  expectedDuration?: number;
  initialPosition?: number;
  autoPlay?: boolean;
  onPositionChange?: (seconds: number) => void;
  onPlaybackError?: () => void;
}

export const formatTime = (seconds: number): string => {
  if (!isFinite(seconds) || isNaN(seconds) || seconds < 0) return '00:00';
  const totalSecs = Math.floor(seconds);
  const hrs = Math.floor(totalSecs / 3600);
  const mins = Math.floor((totalSecs % 3600) / 60);
  const secs = totalSecs % 60;

  if (hrs > 0) {
    return `${hrs}:${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
  }
  return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
};

export const RecordingVideoPlayer: React.FC<RecordingVideoPlayerProps> = ({
  src,
  contentType = 'video/webm',
  expectedDuration = 0,
  initialPosition = 0,
  autoPlay = false,
  onPositionChange,
  onPlaybackError,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);

  const [currentTime, setCurrentTime] = useState<number>(0);
  const [duration, setDuration] = useState<number>(expectedDuration || 0);
  const [bufferedEnd, setBufferedEnd] = useState<number>(0);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [isBuffering, setIsBuffering] = useState<boolean>(false);
  const [volume, setVolume] = useState<number>(1);
  const [isMuted, setIsMuted] = useState<boolean>(false);
  const [playbackRate, setPlaybackRate] = useState<number>(1);
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false);
  const validExpectedDuration =
    typeof expectedDuration === 'number' && Number.isFinite(expectedDuration) && expectedDuration >= 1
      ? expectedDuration
      : 0;
  const hasExpectedDuration = validExpectedDuration >= 1;

  // Preferir la duración real finita del contenedor remuxeado cuando está disponible;
  // si el WebM aún reporta Infinity/0, respaldar con expectedDuration del backend.
  const hasRealMediaDuration = Number.isFinite(duration) && duration >= 1;
  const effectiveDuration = hasRealMediaDuration
    ? duration
    : hasExpectedDuration
      ? validExpectedDuration
      : 0;

  // Resolución del bug de Chromium con archivos WebM sin header Duration (duration = Infinity)
  const resolveChromiumDuration = useCallback(() => {
    const video = videoRef.current;
    if (!video) return;

    if (isFinite(video.duration) && video.duration >= 1) {
      setDuration(video.duration);
      return;
    }

    if (hasExpectedDuration) {
      setDuration(validExpectedDuration);
      return;
    }

    // Forzar al navegador a leer el último cluster del WebM mediante seek temporal
    const onSeeked = () => {
      video.removeEventListener('seeked', onSeeked);
      if (isFinite(video.duration) && video.duration >= 1) {
        setDuration(video.duration);
      }
      video.currentTime = 0;
    };

    video.addEventListener('seeked', onSeeked);
    video.currentTime = 1e10;
  }, [hasExpectedDuration, validExpectedDuration]);

  // Manejo de eventos del elemento <video>
  const handleLoadedMetadata = () => {
    resolveChromiumDuration();
    if (videoRef.current && Number.isFinite(initialPosition) && initialPosition > 0) {
      const maximum = effectiveDuration > 0 ? effectiveDuration : initialPosition;
      videoRef.current.currentTime = Math.min(initialPosition, maximum);
      setCurrentTime(Math.min(initialPosition, maximum));
    }
    if (autoPlay && videoRef.current) {
      videoRef.current.play().catch(() => {
        // Autoplay con audio puede requerir interacción de usuario
      });
    }
  };

  const handleTimeUpdate = () => {
    const video = videoRef.current;
    if (!video) return;
    setCurrentTime(video.currentTime);
    onPositionChange?.(video.currentTime);

    // Calcular buffer progresivo
    if (video.buffered && video.buffered.length > 0) {
      try {
        const end = video.buffered.end(video.buffered.length - 1);
        setBufferedEnd(end);
      } catch {
        // ignore
      }
    }

    // Si el navegador descubrió la duración real del video durante la reproducción, sincronizarla
    if (isFinite(video.duration) && video.duration >= 1 && Math.abs(duration - video.duration) > 1) {
      setDuration(video.duration);
    }
  };

  const togglePlay = useCallback(() => {
    const video = videoRef.current;
    if (!video) return;

    if (video.paused || video.ended) {
      video.play().catch(() => {});
    } else {
      video.pause();
    }
  }, []);

  const skipSeconds = useCallback((seconds: number) => {
    const video = videoRef.current;
    if (!video) return;
    const max = effectiveDuration > 0 ? effectiveDuration : video.duration || 99999;
    const nextTime = Math.max(0, Math.min(max, video.currentTime + seconds));
    video.currentTime = nextTime;
    setCurrentTime(nextTime);
    onPositionChange?.(nextTime);
  }, [effectiveDuration, onPositionChange]);

  const seekTo = (seconds: number) => {
    const video = videoRef.current;
    if (!video || effectiveDuration <= 0) return;
    const nextTime = Math.max(0, Math.min(effectiveDuration, seconds));
    video.currentTime = nextTime;
    setCurrentTime(nextTime);
    onPositionChange?.(nextTime);
  };

  // Volumen
  const handleVolumeChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const val = parseFloat(e.target.value);
    setVolume(val);
    if (videoRef.current) {
      videoRef.current.volume = val;
      videoRef.current.muted = val === 0;
      setIsMuted(val === 0);
    }
  };

  const toggleMute = useCallback(() => {
    const video = videoRef.current;
    if (!video) return;
    if (isMuted) {
      video.muted = false;
      const restoredVolume = volume || 1;
      video.volume = restoredVolume;
      setVolume(restoredVolume);
      setIsMuted(false);
    } else {
      video.muted = true;
      setIsMuted(true);
    }
  }, [isMuted, volume]);

  // Velocidad de reproducción
  const speedOptions = [0.75, 1, 1.25, 1.5, 2];
  const cyclePlaybackRate = () => {
    const video = videoRef.current;
    if (!video) return;
    const currentIndex = speedOptions.indexOf(playbackRate);
    const nextRate = speedOptions[(currentIndex + 1) % speedOptions.length];
    video.playbackRate = nextRate;
    setPlaybackRate(nextRate);
  };

  // Pantalla completa
  const toggleFullscreen = () => {
    const container = containerRef.current;
    if (!container) return;

    if (document.fullscreenElement === container) {
      document.exitFullscreen?.().catch(() => {});
    } else if (!document.fullscreenElement) {
      container.requestFullscreen?.().catch(() => {});
    }
  };

  useEffect(() => {
    const handleFullscreenChange = () => {
      setIsFullscreen(document.fullscreenElement === containerRef.current);
    };
    document.addEventListener('fullscreenchange', handleFullscreenChange);
    return () => document.removeEventListener('fullscreenchange', handleFullscreenChange);
  }, []);

  // Los atajos pertenecen al reproductor enfocado, sin interceptar campos o botones.
  const handleKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    const target = event.target as HTMLElement;
    if (event.altKey || event.ctrlKey || event.metaKey ||
        target.closest('input, textarea, select, button, a, [contenteditable]')) return;
    switch (event.code) {
      case 'Space': event.preventDefault(); togglePlay(); break;
      case 'ArrowLeft': event.preventDefault(); skipSeconds(-5); break;
      case 'ArrowRight': event.preventDefault(); skipSeconds(5); break;
      case 'KeyM': event.preventDefault(); toggleMute(); break;
      case 'KeyF': event.preventDefault(); toggleFullscreen(); break;
    }
  };

  useEffect(() => () => {
    const video = videoRef.current;
    if (video) {
      video.pause();
      video.removeAttribute('src');
      video.load();
    }
  }, []);

  const progressPercent = effectiveDuration > 0 ? (currentTime / effectiveDuration) * 100 : 0;
  const bufferPercent = effectiveDuration > 0 ? (bufferedEnd / effectiveDuration) * 100 : 0;

  return (
    <div ref={containerRef} className={styles.player} role="region" aria-label="Reproductor de grabación"
      tabIndex={0} onKeyDown={handleKeyDown} aria-keyshortcuts="Space ArrowLeft ArrowRight M F"
      title="Atajos al enfocar el reproductor: espacio para pausar, flechas para saltar, M para sonido y F para pantalla completa">
      <div className={styles.media}>
        <video
          ref={videoRef} playsInline preload="auto" onClick={togglePlay}
          onLoadedMetadata={handleLoadedMetadata} onTimeUpdate={handleTimeUpdate}
          onPlay={() => { setIsPlaying(true); setIsBuffering(false); }}
          onPause={() => setIsPlaying(false)} onEnded={() => setIsPlaying(false)}
          onWaiting={() => setIsBuffering(true)} onPlaying={() => setIsBuffering(false)}
          onError={onPlaybackError}
        >
          <source src={src} type={contentType} />
          Tu navegador no soporta la reproducción de video HTML5.
        </video>
        {!isPlaying && !isBuffering && (
          <button type="button" className={styles.centerPlay} onClick={togglePlay} aria-label="Reproducir grabación">
            <Play aria-hidden="true" size={26} fill="currentColor" />
          </button>
        )}
        {isBuffering && (
          <div className={styles.buffering} role="status">
            <LoaderCircle className={styles.spinner} size={32} aria-hidden="true" />
            <span>Cargando fragmento…</span>
          </div>
        )}
      </div>
      <div className={styles.controls} role="group" aria-label="Controles de reproducción">
        <div className={styles.timelineRow}>
          <div className={styles.timeline}>
            <div className={styles.timelineTrack} aria-hidden="true">
              <div className={styles.buffer} style={{ width: `${Math.min(100, bufferPercent)}%` }} />
              <div className={styles.progress} style={{ width: `${Math.min(100, Math.max(0, progressPercent))}%` }} />
            </div>
            <input type="range" min="0" max={effectiveDuration || 1} step="0.1"
              value={Math.min(currentTime, effectiveDuration)} disabled={effectiveDuration <= 0}
              onChange={event => seekTo(Number(event.target.value))}
              aria-label="Posición de reproducción"
              aria-valuetext={`${formatTime(currentTime)} de ${formatTime(effectiveDuration)}`} />
          </div>
          <span className={styles.time} aria-label="Tiempo de reproducción">
            <strong>{formatTime(currentTime)}</strong><span> / </span>{effectiveDuration > 0 ? formatTime(effectiveDuration) : '--:--'}
          </span>
        </div>
        <div className={styles.controlRow}>
          <div className={styles.transport} role="group" aria-label="Reproducción y tiempo">
            <button type="button" onClick={togglePlay} aria-label={isPlaying ? 'Pausar' : 'Reproducir'}
              title={isPlaying ? 'Pausar' : 'Reproducir'}>
              {isPlaying ? <Pause aria-hidden="true" size={18} fill="currentColor" /> : <Play aria-hidden="true" size={18} fill="currentColor" />}
            </button>
            <button type="button" onClick={() => skipSeconds(-5)} aria-label="Retroceder 5 segundos" title="Retroceder 5 segundos">
              <RotateCcw aria-hidden="true" size={17} /><span>5s</span>
            </button>
            <button type="button" onClick={() => skipSeconds(5)} aria-label="Avanzar 5 segundos" title="Avanzar 5 segundos">
              <RotateCw aria-hidden="true" size={17} /><span>5s</span>
            </button>
          </div>
          <div className={styles.settings} role="group" aria-label="Sonido y visualización">
            <div className={styles.volume}>
              <button type="button" onClick={toggleMute} aria-label={isMuted ? 'Activar sonido' : 'Silenciar'}
                title={isMuted ? 'Activar sonido' : 'Silenciar'}>
                {isMuted || volume === 0 ? <VolumeX aria-hidden="true" size={19} /> : volume < .5 ? <Volume1 aria-hidden="true" size={19} /> : <Volume2 aria-hidden="true" size={19} />}
              </button>
              <input type="range" min="0" max="1" step="0.05" value={isMuted ? 0 : volume}
                onChange={handleVolumeChange} aria-label="Volumen" aria-valuetext={`${Math.round((isMuted ? 0 : volume) * 100)} %`} />
            </div>
            <button type="button" className={styles.speed} onClick={cyclePlaybackRate}
              aria-label={`Velocidad de reproducción: ${playbackRate}x`} title="Cambiar velocidad de reproducción">
              {playbackRate}x
            </button>
            <button type="button" onClick={toggleFullscreen} aria-label={isFullscreen ? 'Salir de pantalla completa' : 'Pantalla completa'}
              title={isFullscreen ? 'Salir de pantalla completa' : 'Pantalla completa'}>
              {isFullscreen ? <Minimize aria-hidden="true" size={19} /> : <Maximize aria-hidden="true" size={19} />}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
