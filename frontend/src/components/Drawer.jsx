import { useEffect } from "react";
import { AppIcon } from "./AppIcon";

export function Drawer({ open, onClose, title, subtitle, width, side = "right", children, footer }) {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e) => {
      if (e.key === "Escape") onClose?.();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className={`backdrop ${side === "left" ? "backdrop-left" : ""}`}
      role="dialog"
      aria-modal="true"
      aria-label={title}
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose?.();
      }}
    >
      <div
        className={`drawer ${side === "left" ? "drawer-left" : ""}`}
        style={width ? { width } : undefined}
      >
        <div className="drawer-header">
          <div>
            <h2 style={{ fontSize: 15, fontWeight: 600 }}>{title}</h2>
            {subtitle ? (
              <p style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 2 }}>
                {subtitle}
              </p>
            ) : null}
          </div>
          <button
            type="button"
            className="btn btn-ghost btn-icon"
            onClick={onClose}
            aria-label={`Close ${title}`}
          >
            <AppIcon name="x" size={16} />
          </button>
        </div>
        <div className="drawer-body">{children}</div>
        {footer ? <div className="drawer-footer">{footer}</div> : null}
      </div>
    </div>
  );
}

export function Dialog({ open, onClose, title, subtitle, maxWidth, children, footer }) {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e) => {
      if (e.key === "Escape") onClose?.();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="backdrop backdrop-center"
      role="dialog"
      aria-modal="true"
      aria-label={title}
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose?.();
      }}
    >
      <div className="dialog" style={maxWidth ? { width: `min(${maxWidth}, 100%)` } : undefined}>
        <div className="dialog-header">
          <div>
            <h2 style={{ fontSize: 15, fontWeight: 600 }}>{title}</h2>
            {subtitle ? (
              <p style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 2 }}>
                {subtitle}
              </p>
            ) : null}
          </div>
          <button
            type="button"
            className="btn btn-ghost btn-icon"
            onClick={onClose}
            aria-label={`Close ${title}`}
          >
            <AppIcon name="x" size={16} />
          </button>
        </div>
        <div className="dialog-body">{children}</div>
        {footer ? <div className="dialog-footer">{footer}</div> : null}
      </div>
    </div>
  );
}
