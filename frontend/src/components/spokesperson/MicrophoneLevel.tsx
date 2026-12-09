'use client';

import { useEffect, useState } from 'react';
import styles from './MicrophoneLevel.module.css';

interface MicrophoneLevelProps {
  stream: MediaStream;
  paused: boolean;
}

const thresholds = [0.08, 0.2, 0.36, 0.55, 0.78];

export function MicrophoneLevel({ stream, paused }: MicrophoneLevelProps) {
  const [level, setLevel] = useState(0);

  useEffect(() => {
    if (paused || stream.getAudioTracks().length === 0) return;

    const context = new AudioContext();
    const source = context.createMediaStreamSource(stream);
    const analyser = context.createAnalyser();
    analyser.fftSize = 1024;
    source.connect(analyser);
    const samples = new Uint8Array(analyser.fftSize);

    const timer = window.setInterval(() => {
      analyser.getByteTimeDomainData(samples);
      let sum = 0;
      for (const sample of samples) {
        const amplitude = (sample - 128) / 128;
        sum += amplitude * amplitude;
      }
      setLevel(Math.min(1, Math.sqrt(sum / samples.length) * 8));
    }, 100);

    return () => {
      window.clearInterval(timer);
      source.disconnect();
      analyser.disconnect();
      void context.close();
    };
  }, [stream, paused]);

  return (
    <div className={styles.meter} aria-label={paused ? 'Micrófono en pausa' : 'Nivel del micrófono'}>
      <span className={styles.label}>Micrófono</span>
      <span className={styles.bars} aria-hidden="true">
        {thresholds.map((threshold) => (
          <span
            key={threshold}
            className={`${styles.bar} ${!paused && level >= threshold ? styles.active : ''}`}
          />
        ))}
      </span>
    </div>
  );
}
