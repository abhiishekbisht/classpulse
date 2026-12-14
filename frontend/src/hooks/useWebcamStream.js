import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../services/api";

export function useWebcamStream() {
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const timerRef = useRef(null);
  const inflightRef = useRef(false);
  const seqRef = useRef(0);
  const startedAtRef = useRef(0);
  const sessionIdRef = useRef(null);

  const [devices, setDevices] = useState([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState("");
  const [cameraReady, setCameraReady] = useState(false);
  const [detecting, setDetecting] = useState(false);
  const [sessionId, setSessionId] = useState(null);
  const [telemetry, setTelemetry] = useState(null);
  const [error, setError] = useState(null);

  const refreshDevices = useCallback(async () => {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    const list = await navigator.mediaDevices.enumerateDevices().catch(() => []);
    const cams = list.filter((d) => d.kind === "videoinput");
    setDevices(cams);
    if (!selectedDeviceId && cams[0]?.deviceId) {
      setSelectedDeviceId(cams[0].deviceId);
    }
  }, [selectedDeviceId]);

  const stopDetection = useCallback(async () => {
    if (timerRef.current) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    const sid = sessionIdRef.current;
    sessionIdRef.current = null;
    setDetecting(false);
    if (sid) {
      await api.stopWebcam(sid).catch(() => {});
    }
  }, []);

  const disconnectCamera = useCallback(async () => {
    await stopDetection();
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    setCameraReady(false);
    setTelemetry(null);
  }, [stopDetection]);

  const connectCamera = useCallback(
    async (deviceId = selectedDeviceId) => {
      setError(null);
      if (!navigator.mediaDevices?.getUserMedia) {
        setError("Camera access is not supported in this browser context.");
        return false;
      }
      try {
        if (streamRef.current) {
          streamRef.current.getTracks().forEach((t) => t.stop());
        }
        const mediaStream = await navigator.mediaDevices.getUserMedia({
          video: deviceId ? { deviceId: { exact: deviceId } } : true,
          audio: false,
        });
        streamRef.current = mediaStream;
        if (videoRef.current) {
          videoRef.current.srcObject = mediaStream;
          await videoRef.current.play().catch(() => {});
        }
        setCameraReady(true);
        await refreshDevices();
        return true;
      } catch (err) {
        setCameraReady(false);
        setError(
          err?.name === "NotAllowedError"
            ? "Camera permission denied. Allow camera access in your browser."
            : err?.message || "Unable to open camera."
        );
        return false;
      }
    },
    [refreshDevices, selectedDeviceId]
  );

  const startDetection = useCallback(
    async ({ lecture_occurrence_id = null } = {}) => {
      if (!cameraReady || !videoRef.current) {
        setError("Connect a camera before starting detection.");
        return null;
      }
      setError(null);
      const label =
        devices.find((d) => d.deviceId === selectedDeviceId)?.label || "Local webcam";
      const res = await api.startWebcam({ camera_label: label, lecture_occurrence_id });
      const sid = res.session_id;
      sessionIdRef.current = sid;
      setSessionId(sid);
      setDetecting(true);
      seqRef.current = 0;
      startedAtRef.current = performance.now();

      const offscreen = document.createElement("canvas");
      timerRef.current = window.setInterval(async () => {
        if (inflightRef.current || !sessionIdRef.current || !videoRef.current) return;
        const vid = videoRef.current;
        if (!vid.videoWidth || !vid.videoHeight) return;

        inflightRef.current = true;
        try {
          offscreen.width = vid.videoWidth;
          offscreen.height = vid.videoHeight;
          const ctx = offscreen.getContext("2d");
          ctx.drawImage(vid, 0, 0, offscreen.width, offscreen.height);
          const blob = await new Promise((resolve) =>
            offscreen.toBlob(resolve, "image/jpeg", 0.82)
          );
          if (!blob || !sessionIdRef.current) return;
          const seq = seqRef.current++;
          const clientTs = (performance.now() - startedAtRef.current) / 1000;
          const result = await api.sendWebcamFrame(sessionIdRef.current, seq, clientTs, blob);
          if (!result?.dropped) {
            setTelemetry(result);
          }
        } catch (err) {
          setError(err.message || "Webcam frame processing failed.");
        } finally {
          inflightRef.current = false;
        }
      }, 200); // 5 FPS bounded capture

      return sid;
    },
    [cameraReady, devices, selectedDeviceId]
  );

  useEffect(() => {
    refreshDevices();
    return () => {
      disconnectCamera();
    };
  }, []);

  return {
    videoRef,
    devices,
    selectedDeviceId,
    setSelectedDeviceId,
    cameraReady,
    detecting,
    sessionId,
    telemetry,
    error,
    setError,
    connectCamera,
    disconnectCamera,
    startDetection,
    stopDetection,
  };
}
