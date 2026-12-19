import { useState } from 'react';
import clsx from 'clsx';
import { Minus, Plus, RotateCcw } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import {
  UI_SCALE_MAX,
  UI_SCALE_MIN,
  UI_SCALE_STEP,
  useUiScaleStore,
} from '@/stores/uiScaleStore';
import { detectPlatform } from '@/utils/paths';

const PRESETS = [50, 80, 100, 125, 150, 200];

export function UiScaleControl() {
  const { t } = useTranslation();
  const { percent, error, apply } = useUiScaleStore();
  // Don't resize the viewport under the pointer while the thumb is being dragged.
  const [preview, setPreview] = useState<number | null>(null);
  const value = preview ?? percent;
  return (
    <div className="mp-card @container">
      <div className="mp-card-head flex-wrap [@media(max-height:360px)]:py-0.5!">
        <h3 className="mp-card-title" id="ui-scale-title">
          {t('settings.uiScale')}
          <span className="ml-2 tabular-nums text-accent">{value}%</span>
        </h3>
        <button
          type="button"
          className="mp-btn mp-btn-sm mp-btn-ghost"
          onClick={() => void apply(100)}
          disabled={percent === 100 && !error}
        >
          <RotateCcw size={14} aria-hidden />
          {t('common.reset')}
          <kbd className="hidden @[330px]:inline text-xs text-text-muted">
            {detectPlatform() === 'macos' ? '⌘+0' : 'Ctrl+0'}
          </kbd>
        </button>
      </div>
      <div className="space-y-3 p-4 [@media(max-height:360px)]:pt-1">
        <div className="flex items-center gap-3">
          <button
            type="button"
            className="mp-icon-btn"
            aria-label={t('settings.uiScaleDecrease')}
            disabled={percent <= UI_SCALE_MIN}
            onClick={() => void apply(percent - UI_SCALE_STEP)}
          >
            <Minus size={16} aria-hidden />
          </button>
          <input
            type="range"
            aria-label={t('settings.uiScale')}
            aria-valuetext={`${value}%`}
            min={UI_SCALE_MIN}
            max={UI_SCALE_MAX}
            step={UI_SCALE_STEP}
            value={value}
            onPointerDown={(e) => {
              if (e.button !== 0) return;
              e.currentTarget.setPointerCapture(e.pointerId);
              setPreview(percent);
            }}
            onChange={(e) => {
              if (preview === null) void apply(e.target.valueAsNumber);
              else setPreview(e.target.valueAsNumber);
            }}
            onPointerUp={(e) => {
              if (preview === null) return;
              setPreview(null);
              void apply(e.currentTarget.valueAsNumber);
            }}
            onLostPointerCapture={() => setPreview(null)}
            className="min-w-0 flex-1 accent-accent cursor-pointer"
          />
          <button
            type="button"
            className="mp-icon-btn"
            aria-label={t('settings.uiScaleIncrease')}
            disabled={percent >= UI_SCALE_MAX}
            onClick={() => void apply(percent + UI_SCALE_STEP)}
          >
            <Plus size={16} aria-hidden />
          </button>
        </div>
        <div
          role="group"
          aria-labelledby="ui-scale-title"
          className="grid grid-cols-3 @[460px]:grid-cols-6 gap-2"
        >
          {PRESETS.map((preset) => (
            <button
              key={preset}
              type="button"
              aria-pressed={value === preset}
              onClick={() => void apply(preset)}
              className={clsx(
                'h-9 rounded-[8px] border text-[13px] tabular-nums transition-colors',
                value === preset
                  ? 'border-accent bg-[var(--mp-selected-bg)] text-accent font-semibold'
                  : 'border-border bg-bg-canvas text-text-secondary hover:border-border-strong hover:text-text-primary font-medium',
              )}
            >
              {preset}%
            </button>
          ))}
        </div>
        <p className="text-xs leading-5 text-text-secondary">{t('settings.uiScaleHint')}</p>
        {error && <p role="alert" className="text-xs text-error">{t(`settings.${error}`)}</p>}
      </div>
    </div>
  );
}
