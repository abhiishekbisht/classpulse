/* Safe DOM renderer for ClassPulse Class Start & Early End Report cards */
(function () {
  function safeUrl(url) {
    if (typeof url !== "string") return null;
    const trimmed = url.trim();
    if (trimmed.startsWith("/api/") || trimmed.startsWith("/static/")) return trimmed;
    return null;
  }

  function fmtDate(isoOrDate) {
    if (!isoOrDate) return "—";
    const d = new Date(isoOrDate.length === 10 ? isoOrDate + "T00:00:00Z" : isoOrDate);
    if (Number.isNaN(d.getTime())) return String(isoOrDate);
    return d.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" });
  }

  function fmtTime(iso, timeZone = "UTC") {
    if (!iso) return "—";
    if (iso === "Not attended") return "Not attended";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return String(iso).slice(11, 16) || String(iso);
    return new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone }).format(d);
  }

  function toneForStatus(status) {
    const s = String(status || "").toUpperCase();
    if (s.includes("ON_TIME") || s === "RETURNED_BEFORE_END") return "ok";
    if (s.includes("LATE") || s.includes("UNCERTAIN") || s.includes("INSUFFICIENT")) return "warn";
    if (s.includes("NOT_ATTENDED") || s.includes("ENDED_EARLY") || s.includes("EARLY")) return "danger";
    return "neutral";
  }

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function renderTimelineBar(barEl, timeline, totalDurationS) {
    barEl.replaceChildren();
    const dur = Math.max(1e-6, Number(totalDurationS) || 0);
    if (!Array.isArray(timeline) || !timeline.length || dur <= 0) {
      const seg = el("span", "cp-rpt__seg cp-rpt__seg--no_data");
      seg.style.width = "100%";
      barEl.appendChild(seg);
      return;
    }
    timeline.forEach((item) => {
      const s = Math.max(0, Number(item.start) || 0);
      const e = Math.min(dur, Number(item.end) || 0);
      if (e <= s) return;
      const pct = ((e - s) / dur) * 100;
      const st = ["present", "inferred", "absent", "unknown", "no_data"].includes(item.state)
        ? item.state
        : "unknown";
      const seg = el("span", `cp-rpt__seg cp-rpt__seg--${st}`);
      seg.style.width = `${pct.toFixed(3)}%`;
      seg.title = `${st}: ${s.toFixed(1)}s - ${e.toFixed(1)}s`;
      barEl.appendChild(seg);
    });
  }

  function renderEvidenceGrid(container, items, timeZone) {
    container.replaceChildren();
    const list = Array.isArray(items) ? items : [];
    container.dataset.count = String(list.length || 1);
    if (!list.length) {
      const fig = el("figure", "cp-rpt__ev");
      const media = el("div", "cp-rpt__ev-media", "Evidence unavailable");
      const cap = el("figcaption");
      cap.appendChild(el("strong", "", "No captured frames"));
      cap.appendChild(el("span", "", "—"));
      fig.appendChild(media);
      fig.appendChild(cap);
      container.appendChild(fig);
      return;
    }
    list.forEach((item) => {
      const fig = el("figure", "cp-rpt__ev");
      const media = el("div", "cp-rpt__ev-media");
      const src = safeUrl(item.url);
      if (src) {
        const img = document.createElement("img");
        img.src = src;
        img.alt = String(item.label || "Evidence frame");
        img.loading = "lazy";
        img.onerror = () => {
          media.replaceChildren(el("span", "", "Evidence unavailable"));
        };
        media.appendChild(img);
      } else {
        media.textContent = "Evidence unavailable";
      }
      const cap = el("figcaption");
      cap.appendChild(el("strong", "", item.label || "Evidence frame"));
      const metaParts = [];
      if (item.time) metaParts.push(fmtTime(item.time, timeZone));
      if (item.teacher_confidence != null) metaParts.push(`Teacher ${Math.round(Number(item.teacher_confidence) * (Number(item.teacher_confidence) <= 1 ? 100 : 1))}%`);
      if (item.person_confidence != null) metaParts.push(`Person ${Math.round(Number(item.person_confidence) * (Number(item.person_confidence) <= 1 ? 100 : 1))}%`);
      cap.appendChild(el("span", "", metaParts.join(" · ") || "—"));
      fig.appendChild(media);
      fig.appendChild(cap);
      container.appendChild(fig);
    });
  }

  function renderCard(container, r, kind) {
    container.replaceChildren();
    const card = el("article", "cp-rpt-card");
    card.dataset.report = kind;
    card.dataset.tone = toneForStatus(r.status);

    // Header
    const head = el("header", "cp-rpt__head");
    const hLeft = el("div");
    hLeft.appendChild(el("p", "cp-rpt__eyebrow", kind === "class-start" ? "ClassPulse · Class Start Report" : "ClassPulse · Early End Report"));
    hLeft.appendChild(el("h2", "cp-rpt__title", `${r.room_code || "Classroom"} · ${r.subject || r.period || "Lecture"}`));
    hLeft.appendChild(el("p", "cp-rpt__sub", `${fmtDate(r.date || r.scheduled_start)} · Generated ${fmtTime(r.generated_at)} UTC · ${r.lifecycle || "PROVISIONAL"}`));
    head.appendChild(hLeft);
    head.appendChild(el("span", "cp-rpt__pill", r.status || "PENDING"));
    card.appendChild(head);

    // 4 key-figure tiles
    const strip = el("section", "cp-rpt__strip");
    const lectureTime = (value) => fmtTime(value, r.timezone);
    const tiles = kind === "class-start"
      ? [
          ["Scheduled start", lectureTime(r.scheduled_start), r.timezone || "UTC", false],
          ["Actual start", lectureTime(r.actual_start), "Confirmed role observation", true],
          ["Minutes late", r.late_minutes != null ? `${r.late_minutes} min` : "—",
            r.delay_beyond_grace_seconds == null ? "Backend-calculated delay" : `${r.delay_beyond_grace_seconds}s beyond grace`, true],
          ["Status", r.status || "PENDING", r.identity_verification_status || "UNVERIFIED_ROLE_INFERENCE_ONLY", true],
        ]
      : [
          ["Scheduled end", lectureTime(r.scheduled_end), r.timezone || "UTC", false],
          ["Departure", lectureTime(r.departure_at), "Last supported observation", true],
          ["Final early end", r.left_early_minutes != null ? `${r.left_early_minutes} min` : "0 min", "After accounting for returns", true],
          ["Return time", r.returned_at ? lectureTime(r.returned_at) : "Did not return", `Temp absence: ${r.temporary_absence_seconds || 0}s`, false],
        ];
    tiles.forEach(([lbl, val, hint, accent]) => {
      const tile = el("div", `cp-rpt__tile${accent ? " cp-rpt__tile--accent" : ""}`);
      tile.appendChild(el("span", "cp-rpt__tile-label", lbl));
      tile.appendChild(el("span", `cp-rpt__tile-value${String(val).length > 8 ? " cp-rpt__tile-value--sm" : ""}`, val));
      tile.appendChild(el("span", "cp-rpt__tile-hint", hint));
      strip.appendChild(tile);
    });
    card.appendChild(strip);

    // Canonical Timeline
    const secTl = el("section", "cp-rpt__sec");
    secTl.appendChild(el("h3", "cp-rpt__h", kind === "class-start" ? "Arrival window (canonical timeline)" : "Class period (canonical timeline)"));
    const track = el("div", "cp-rpt__track");
    const bar = el("div", "cp-rpt__bar");
    const durS = kind === "class-start"
      ? (Number((r.policy_snapshot || {}).arrival_window_seconds) || 900)
      : Math.max(1, r.scheduled_duration_seconds ??
        (r.scheduled_start && r.scheduled_end ? (new Date(r.scheduled_end) - new Date(r.scheduled_start)) / 1000 : 3300));
    renderTimelineBar(bar, r.canonical_timeline || [], durS);
    track.appendChild(bar);
    const legend = el("div", "cp-rpt__legend");
    [
      ["var(--cp-rpt-green)", "Confirmed presence"],
      ["var(--cp-rpt-inferred)", "Inferred presence"],
      ["var(--cp-rpt-red)", "Confirmed absence"],
      ["var(--cp-rpt-amber)", "Uncertain"],
      ["var(--cp-rpt-slate)", "Missing footage"],
    ].forEach(([color, label]) => {
      const sp = el("span");
      const dot = el("i");
      dot.style.setProperty("--c", color);
      sp.appendChild(dot);
      sp.appendChild(document.createTextNode(label));
      legend.appendChild(sp);
    });
    secTl.appendChild(track);
    secTl.appendChild(legend);
    card.appendChild(secTl);

    // Class details
    const secDet = el("section", "cp-rpt__sec");
    secDet.appendChild(el("h3", "cp-rpt__h", "Class details"));
    const facts = el("dl", "cp-rpt__facts");
    const details = [
      ["Date", fmtDate(r.date || r.scheduled_start)],
      ["Room", r.room_code || "—"],
      ["Period", r.subject || r.period || "—"],
      ["Scheduled Teacher (Timetable Only)", r.faculty_name || "—"],
      ...[
        ["Presence", r.presence_seconds],
        ["Confirmed absence", r.absence_seconds],
        ["Uncertain", r.uncertain_seconds],
        ["Missing footage", r.missing_footage_seconds],
      ].filter(([, value]) => value != null).map(([label, value]) => [label, `${Number(value.toFixed(3))}s`]),
    ];
    details.forEach(([k, v]) => {
      const f = el("div", "cp-rpt__fact");
      f.appendChild(el("dt", "", k));
      f.appendChild(el("dd", "", v));
      facts.appendChild(f);
    });
    secDet.appendChild(facts);
    card.appendChild(secDet);

    // Evidence
    const secEv = el("section", "cp-rpt__sec");
    secEv.appendChild(el("h3", "cp-rpt__h", "Evidence"));
    const evGrid = el("div", "cp-rpt__evidence");
    renderEvidenceGrid(evGrid, r.evidence || [], r.timezone);
    secEv.appendChild(evGrid);
    card.appendChild(secEv);

    // Footer & Exports
    const foot = el("footer", "cp-rpt__foot");
    const meta = el("p", "cp-rpt__meta");
    const pol = r.policy_snapshot || {};
    meta.appendChild(el("span", "", `Policy: grace ${Math.round((pol.arrival_grace_seconds || 300) / 60)} min · cutoff ${Math.round((pol.early_end_cutoff_seconds || 300) / 60)} min · 75% criterion`));
    meta.appendChild(el("span", "", "Teacher role inferred from video; scheduled faculty identity is unverified."));
    foot.appendChild(meta);

    const acts = el("div", "cp-rpt__actions");
    ["pdf", "csv", "json"].forEach((fmt) => {
      const a = el("a", "cp-rpt__btn", fmt.toUpperCase());
      a.href = `/api/reports/${kind}/${encodeURIComponent(r.id)}/export?format=${fmt}`;
      acts.appendChild(a);
    });
    foot.appendChild(acts);
    card.appendChild(foot);

    container.appendChild(card);
  }

  window.ClassPulseReports = {
    classStart: (root, payload) => renderCard(root, payload, "class-start"),
    earlyEnd: (root, payload) => renderCard(root, payload, "early-end"),
  };
})();
