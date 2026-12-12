import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import clsx from 'clsx';
import { AlertTriangle, Pin, PinOff } from 'lucide-react';
import { useShallow } from 'zustand/react/shallow';

import { useAppStore } from '@/stores/appStore';
import { ModalPortal } from '@/components/ui/Modal';
import { SwitchTrack } from '@/components/ui/SwitchTrack';

/**
 * 状态栏「窗口置顶（Pin）」入口。
 *
 * 置顶后整窗鼠标穿透是固定行为，因此弹层里必须把「按住 Alt 才能操作窗口」写得足够显眼——
 * 这是玩家解除置顶的唯一入口，藏起来等于把人锁在点不动的窗口里。
 */
export function WindowPinControl() {
  const { t } = useTranslation();
  const { windowPin, setWindowPin } = useAppStore(
    useShallow((state) => ({
      windowPin: state.windowPin,
      setWindowPin: state.setWindowPin,
    })),
  );

  const [open, setOpen] = useState(false);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState<{ right: number; bottom: number }>({
    right: 8,
    bottom: 40,
  });

  const updatePosition = useCallback(() => {
    const rect = buttonRef.current?.getBoundingClientRect();
    if (!rect) return;
    setPosition({
      right: Math.max(8, window.innerWidth - rect.right),
      bottom: Math.max(8, window.innerHeight - rect.top + 8),
    });
  }, []);

  useLayoutEffect(() => {
    if (!open) return;
    updatePosition();
  }, [open, updatePosition]);

  useEffect(() => {
    if (!open) return;

    const handlePointerDown = (event: MouseEvent) => {
      const target = event.target as Node | null;
      if (!target) return;
      if (panelRef.current?.contains(target) || buttonRef.current?.contains(target)) return;
      setOpen(false);
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    const handleResize = () => updatePosition();

    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    window.addEventListener('resize', handleResize);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
      window.removeEventListener('resize', handleResize);
    };
  }, [open, updatePosition]);

  const pinned = windowPin.enabled;
  const clickThroughActive = pinned && windowPin.clickThrough;

  return (
    <>
      <button
        ref={buttonRef}
        type="button"
        data-testid="statusbar-window-pin"
        aria-pressed={pinned}
        onClick={() => {
          setOpen((prev) => !prev);
          updatePosition();
        }}
        title={pinned ? t('windowPin.pinned') : t('windowPin.title')}
        aria-label={pinned ? t('windowPin.pinned') : t('windowPin.title')}
        className={clsx(
          'w-6 h-6 rounded-[4px] inline-flex items-center justify-center transition-colors',
          pinned
            ? 'text-accent bg-[var(--mp-accent-soft)]'
            : 'text-text-secondary hover:bg-bg-hover hover:text-text-primary',
        )}
      >
        {pinned ? <Pin className="w-3.5 h-3.5" /> : <PinOff className="w-3.5 h-3.5" />}
      </button>

      {open && (
        <ModalPortal>
          <div
            ref={panelRef}
            role="dialog"
            aria-label={t('windowPin.title')}
            style={{ right: position.right, bottom: position.bottom }}
            className="fixed z-[300] w-[19rem] rounded-lg border border-border-strong bg-bg-elevated shadow-xl p-3 space-y-3 text-xs text-text-secondary"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-text-primary">{t('windowPin.title')}</span>
              <button
                type="button"
                role="switch"
                aria-checked={pinned}
                onClick={() => setWindowPin({ enabled: !pinned })}
                className="inline-flex items-center"
                title={t('windowPin.enable')}
              >
                <SwitchTrack checked={pinned} compact />
              </button>
            </div>

            <p className="leading-relaxed text-text-muted">{t('windowPin.hint')}</p>

            <div className={clsx('space-y-1', !pinned && 'opacity-50')}>
              <div className="flex items-center justify-between gap-2">
                <span>{t('windowPin.clickThrough')}</span>
                <button
                  type="button"
                  role="switch"
                  aria-checked={windowPin.clickThrough}
                  disabled={!pinned}
                  onClick={() => setWindowPin({ clickThrough: !windowPin.clickThrough })}
                  className="inline-flex items-center disabled:cursor-not-allowed"
                  title={t('windowPin.clickThrough')}
                >
                  <SwitchTrack checked={windowPin.clickThrough} compact />
                </button>
              </div>
              <p className="leading-relaxed text-text-muted">{t('windowPin.clickThroughHint')}</p>
            </div>

            {/* 穿透期间整窗收不到鼠标事件，Alt 是唯一的解除入口，必须一眼能看到 */}
            <div
              className={clsx(
                'rounded-md border px-2.5 py-2 space-y-1',
                clickThroughActive
                  ? 'border-warning/60 bg-warning/15 text-warning'
                  : 'border-warning/35 bg-warning/10 text-warning',
              )}
            >
              <div className="flex items-center gap-1.5 font-semibold">
                <AlertTriangle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                <span>{t('windowPin.altTitle')}</span>
              </div>
              <p className="leading-relaxed text-text-secondary">
                {t('windowPin.altHintBefore')}
                <kbd className="mp-kbd mx-1 !h-5 !px-1.5 !rounded-[4px] align-middle">Alt</kbd>
                {t('windowPin.altHintAfter')}
              </p>
            </div>

            <div className={clsx('space-y-1', !pinned && 'opacity-50')}>
              <div className="flex items-center justify-between">
                <span>{t('windowPin.opacity')}</span>
                <span className="font-mono tabular-nums text-text-primary">
                  {windowPin.opacity}%
                </span>
              </div>
              <input
                type="range"
                min={40}
                max={100}
                step={1}
                value={windowPin.opacity}
                disabled={!pinned}
                onChange={(event) => setWindowPin({ opacity: Number(event.target.value) })}
                className="w-full accent-[var(--color-accent)] cursor-pointer disabled:cursor-not-allowed"
              />
            </div>

            <p className="leading-relaxed text-text-muted">{t('windowPin.noPersistHint')}</p>
          </div>
        </ModalPortal>
      )}
    </>
  );
}
