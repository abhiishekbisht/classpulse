import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { Icon } from "@iconify/react";

const FeedbackContext = createContext(null);

let _toastCounter = 0;

export function FeedbackProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const [confirmState, setConfirmState] = useState(null);
  const [confirmBusy, setConfirmBusy] = useState(false);
  const [confirmError, setConfirmError] = useState("");
  const [inputState, setInputState] = useState(null);
  const [inputValue, setInputValue] = useState("");
  const [inputBusy, setInputBusy] = useState(false);
  const [inputError, setInputError] = useState("");

  const dismissToast = useCallback((id) => {
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const toast = useCallback(
    (message, type = "info", durationMs = 4500) => {
      const id = ++_toastCounter;
      setToasts((prev) => [...prev.slice(-4), { id, message: String(message || ""), type }]);
      if (durationMs > 0) {
        window.setTimeout(() => {
          setToasts((prev) => prev.filter((item) => item.id !== id));
        }, durationMs);
      }
      return id;
    },
    []
  );

  const confirm = useCallback((options) => {
    return new Promise((resolve) => {
      setConfirmError("");
      setConfirmBusy(false);
      setConfirmState({
        title: options?.title || "Confirm action",
        description: options?.description || "",
        impact: options?.impact || "",
        confirmLabel: options?.confirmLabel || "Confirm",
        cancelLabel: options?.cancelLabel || "Cancel",
        danger: Boolean(options?.danger),
        onConfirm: options?.onConfirm || null,
        resolve,
      });
    });
  }, []);

  const promptInput = useCallback((options) => {
    return new Promise((resolve) => {
      setInputError("");
      setInputBusy(false);
      setInputValue(options?.initialValue || "");
      setInputState({
        title: options?.title || "Enter value",
        description: options?.description || "",
        label: options?.label || "Value",
        placeholder: options?.placeholder || "",
        type: options?.type || "text",
        confirmLabel: options?.confirmLabel || "Submit",
        cancelLabel: options?.cancelLabel || "Cancel",
        required: options?.required !== false,
        onSubmit: options?.onSubmit || null,
        resolve,
      });
    });
  }, []);

  const closeConfirm = useCallback(
    (result) => {
      if (confirmBusy) return;
      if (confirmState?.resolve) {
        confirmState.resolve(result);
      }
      setConfirmState(null);
      setConfirmError("");
    },
    [confirmBusy, confirmState]
  );

  const handleConfirmAccept = useCallback(async () => {
    if (!confirmState || confirmBusy) return;
    if (typeof confirmState.onConfirm === "function") {
      setConfirmBusy(true);
      setConfirmError("");
      try {
        const res = await confirmState.onConfirm();
        setConfirmBusy(false);
        confirmState.resolve(res === undefined ? true : res);
        setConfirmState(null);
      } catch (err) {
        setConfirmBusy(false);
        setConfirmError(err?.message || "Action failed.");
      }
      return;
    }
    confirmState.resolve(true);
    setConfirmState(null);
  }, [confirmBusy, confirmState]);

  const closeInput = useCallback(
    (result) => {
      if (inputBusy) return;
      if (inputState?.resolve) {
        inputState.resolve(result);
      }
      setInputState(null);
      setInputError("");
    },
    [inputBusy, inputState]
  );

  const handleInputAccept = useCallback(
    async (e) => {
      e.preventDefault();
      if (!inputState || inputBusy) return;
      if (inputState.required && !inputValue.trim()) {
        setInputError(`${inputState.label} is required.`);
        return;
      }
      if (typeof inputState.onSubmit === "function") {
        setInputBusy(true);
        setInputError("");
        try {
          await inputState.onSubmit(inputValue);
          setInputBusy(false);
          inputState.resolve(inputValue);
          setInputState(null);
        } catch (err) {
          setInputBusy(false);
          setInputError(err?.message || "Request failed.");
        }
        return;
      }
      inputState.resolve(inputValue);
      setInputState(null);
    },
    [inputBusy, inputState, inputValue]
  );

  useEffect(() => {
    if (!confirmState && !inputState) return undefined;
    const onKeyDown = (e) => {
      if (e.key === "Escape") {
        if (inputState) closeInput(null);
        else if (confirmState) closeConfirm(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [confirmState, inputState, closeConfirm, closeInput]);

  return (
    <FeedbackContext.Provider value={{ toast, confirm, promptInput }}>
      {children}

      {/* Toast stack */}
      {toasts.length > 0 && (
        <div className="toast-stack" role="region" aria-label="Notifications">
          {toasts.map((item) => {
            const iconName =
              item.type === "error"
                ? "lucide:alert-circle"
                : item.type === "success"
                ? "lucide:check-circle-2"
                : item.type === "warning"
                ? "lucide:alert-triangle"
                : "lucide:info";
            return (
              <div
                key={item.id}
                className={`toast-item toast-item--${item.type}`}
                role={item.type === "error" ? "alert" : "status"}
              >
                <Icon icon={iconName} width={16} height={16} />
                <span className="toast-item__msg">{item.message}</span>
                <button
                  type="button"
                  className="btn-icon"
                  aria-label="Dismiss notification"
                  onClick={() => dismissToast(item.id)}
                >
                  <Icon icon="lucide:x" width={14} height={14} />
                </button>
              </div>
            );
          })}
        </div>
      )}

      {/* Confirm Dialog */}
      {confirmState && (
        <ConfirmDialogModal
          state={confirmState}
          busy={confirmBusy}
          error={confirmError}
          onCancel={() => closeConfirm(false)}
          onConfirm={handleConfirmAccept}
        />
      )}

      {/* Input Dialog */}
      {inputState && (
        <InputDialogModal
          state={inputState}
          value={inputValue}
          setValue={setInputValue}
          busy={inputBusy}
          error={inputError}
          onCancel={() => closeInput(null)}
          onSubmit={handleInputAccept}
        />
      )}
    </FeedbackContext.Provider>
  );
}

function ConfirmDialogModal({ state, busy, error, onCancel, onConfirm }) {
  const cancelBtnRef = useRef(null);
  useEffect(() => {
    cancelBtnRef.current?.focus();
  }, []);

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="confirm-dialog-title"
      onClick={(e) => {
        if (e.target === e.currentTarget && !busy) onCancel();
      }}
    >
      <div className="modal-panel" style={{ maxWidth: 460 }}>
        <div className="modal-head">
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <Icon
              icon={state.danger ? "lucide:alert-triangle" : "lucide:help-circle"}
              width={18}
              height={18}
              style={{ color: state.danger ? "var(--danger)" : "var(--accent)" }}
            />
            <h2 id="confirm-dialog-title" style={{ margin: 0, fontSize: "1rem" }}>
              {state.title}
            </h2>
          </div>
          <button type="button" className="btn-icon" onClick={onCancel} disabled={busy} aria-label="Close">
            <Icon icon="lucide:x" width={16} height={16} />
          </button>
        </div>
        <div className="modal-body" style={{ display: "grid", gap: 12 }}>
          {state.description && (
            <p style={{ margin: 0, color: "var(--text)", fontSize: "0.875rem", lineHeight: 1.5 }}>
              {state.description}
            </p>
          )}
          {state.impact && (
            <div className="notice-banner notice-banner--warning" style={{ fontSize: "0.8125rem" }}>
              <Icon icon="lucide:shield-alert" width={15} height={15} />
              <span>{state.impact}</span>
            </div>
          )}
          {error && (
            <div className="notice-banner notice-banner--error" role="alert">
              <Icon icon="lucide:alert-circle" width={15} height={15} />
              <span>{error}</span>
            </div>
          )}
        </div>
        <div className="modal-foot">
          <button ref={cancelBtnRef} type="button" className="btn btn-ghost" onClick={onCancel} disabled={busy}>
            {state.cancelLabel}
          </button>
          <button
            type="button"
            className={state.danger ? "btn btn-danger" : "btn btn-primary"}
            onClick={onConfirm}
            disabled={busy}
          >
            {busy ? "Processing…" : state.confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}

function InputDialogModal({ state, value, setValue, busy, error, onCancel, onSubmit }) {
  const inputRef = useRef(null);
  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="input-dialog-title"
      onClick={(e) => {
        if (e.target === e.currentTarget && !busy) onCancel();
      }}
    >
      <form className="modal-panel" style={{ maxWidth: 440 }} onSubmit={onSubmit}>
        <div className="modal-head">
          <h2 id="input-dialog-title" style={{ margin: 0, fontSize: "1rem" }}>
            {state.title}
          </h2>
          <button type="button" className="btn-icon" onClick={onCancel} disabled={busy} aria-label="Close">
            <Icon icon="lucide:x" width={16} height={16} />
          </button>
        </div>
        <div className="modal-body" style={{ display: "grid", gap: 12 }}>
          {state.description && (
            <p style={{ margin: 0, color: "var(--muted)", fontSize: "0.875rem", lineHeight: 1.5 }}>
              {state.description}
            </p>
          )}
          <div className="form-field">
            <label htmlFor="input-dialog-field">{state.label}</label>
            <input
              ref={inputRef}
              id="input-dialog-field"
              type={state.type}
              value={value}
              placeholder={state.placeholder}
              onChange={(e) => setValue(e.target.value)}
              disabled={busy}
              autoComplete={state.type === "password" ? "current-password" : "off"}
            />
          </div>
          {error && (
            <div className="notice-banner notice-banner--error" role="alert">
              <Icon icon="lucide:alert-circle" width={15} height={15} />
              <span>{error}</span>
            </div>
          )}
        </div>
        <div className="modal-foot">
          <button type="button" className="btn btn-ghost" onClick={onCancel} disabled={busy}>
            {state.cancelLabel}
          </button>
          <button type="submit" className="btn btn-primary" disabled={busy}>
            {busy ? "Submitting…" : state.confirmLabel}
          </button>
        </div>
      </form>
    </div>
  );
}

export function useFeedback() {
  const ctx = useContext(FeedbackContext);
  if (!ctx) {
    throw new Error("useFeedback must be used within FeedbackProvider");
  }
  return ctx;
}
