import DriveDemo from '../../components/DriveDemo.jsx'
import { directDemoLink } from '../../utils/driveUrl.js'
import { useCallback, useEffect, useRef, useState } from "react";
import {
  ExternalLink,
  FileText,
  Image as ImageIcon,
  Loader2,
  LockKeyhole,
  PlayCircle,
  RefreshCw,
  Video,
} from "lucide-react";
import { fetchAuthorizedFile, IS_MOCK_MODE } from "../../services/evaluatorRepository";
import { cn } from "../../utils/cn";
import {
  getDemoVideoExternalUrl,
  getDemoVideoStatusLabel,
  safeWebUrl,
} from "../../utils/driveUrl.js";
import { InlineAlert } from "./EvaluatorUI";

const TABS = [
  { id: "architecture", label: "Architecture", icon: ImageIcon },
  { id: "documentation", label: "Documentation", icon: FileText },
  { id: "presentation", label: "PPT / Presentation", icon: FileText },
  { id: "demo", label: "Demo Video", icon: Video },
];

async function resolveAuthorizedAsset(blob) {
  if (blob && typeof blob.type === "string" && blob.type.includes("application/json")) {
    const parsed = JSON.parse(await blob.text());
    if (parsed?.preview_url) {
      return { kind: "preview", url: parsed.preview_url };
    }
  }
  return { kind: "blob", url: URL.createObjectURL(blob) };
}

function shouldUseDrivePreview(fileObj) {
  const fileId = String(fileObj?.fileId || "");
  if (!fileId || fileId.startsWith("sb-") || fileId.startsWith("local-")) return false;
  const label = `${fileObj?.fileName || ""} ${fileObj?.name || ""}`;
  const mime = String(fileObj?.mimeType || "");
  return (
    /\.(docx?|pptx?|xlsx?|odp|odt)$/i.test(label) ||
    /word|presentation|spreadsheet|officedocument|vnd\.google-apps/i.test(mime)
  );
}

export default function ProjectPreview({ project }) {
  const [activeTab, setActiveTab] = useState("architecture");
  const revision = JSON.stringify([project?.teamId, project?.id, activeTab,
    project?.architectureImages?.[0]?.fileId, project?.architectureImageUrl,
    (project?.documentation?.[0] ?? project?.documentation)?.fileId, project?.presentation?.fileId, project?.demoVideo?.fileId,
    directDemoLink(project)]);
  return <PreviewPanel key={revision} project={project} activeTab={activeTab} setActiveTab={setActiveTab} />;
}

function PreviewPanel({ project, activeTab, setActiveTab }) {
  const hasImage = project?.architectureImages?.[0]?.fileId ||
    (project?.architectureImageUrl && (IS_MOCK_MODE || !String(project.architectureImageUrl).startsWith("/api/")));
  const [imageStatus, setImageStatus] = useState(hasImage ? "loading" : "empty");
  const [imageRetry, setImageRetry] = useState(0);
  const [archAuthorizedUrl, setArchAuthorizedUrl] = useState(null);
  const [archIsPreviewFrame, setArchIsPreviewFrame] = useState(false);
  const [pdfStatus, setPdfStatus] = useState((project?.documentation?.[0] ?? project?.documentation)?.fileId ? "loading" : "idle");
  const [pdfUrl, setPdfUrl] = useState(null);
  const [pdfError, setPdfError] = useState("");
  const [pdfRetry, setPdfRetry] = useState(0);
  const [pptStatus, setPptStatus] = useState(project?.presentation?.fileId ? "loading" : "idle");
  const [pptUrl, setPptUrl] = useState(null);
  const [pptError, setPptError] = useState("");
  const [pptRetry, setPptRetry] = useState(0);
  const [videoStatus, setVideoStatus] = useState(project?.demoVideo?.fileId ? "loading" : "empty");
  const [videoRetry, setVideoRetry] = useState(0);
  const [videoBlobUrl, setVideoBlobUrl] = useState(null);
  const [videoPreviewUrl, setVideoPreviewUrl] = useState(null);
  const [videoError, setVideoError] = useState("");
  const archObjectUrlRef = useRef(null);
  const pdfObjectUrlRef = useRef(null);
  const pptObjectUrlRef = useRef(null);
  const videoObjectUrlRef = useRef(null);

  const documentation = Array.isArray(project?.documentation) ? project.documentation[0] : project?.documentation;
  const downloadOnly = documentation?.fileId?.startsWith("sb-");
  const presentation = project?.presentation;
  const architectureFile = project?.architectureImages?.[0] || null;
  const driveLink = directDemoLink(project);
  const demoVideo = project?.demoVideo;
  const teamId = project?.teamId || null;

  const revokeArchUrl = useCallback(() => {
    if (archObjectUrlRef.current) {
      URL.revokeObjectURL(archObjectUrlRef.current);
      archObjectUrlRef.current = null;
    }
  }, []);

  const revokePdfUrl = useCallback(() => {
    if (pdfObjectUrlRef.current) {
      URL.revokeObjectURL(pdfObjectUrlRef.current);
      pdfObjectUrlRef.current = null;
    }
  }, []);

  const revokePptUrl = useCallback(() => {
    if (pptObjectUrlRef.current) {
      URL.revokeObjectURL(pptObjectUrlRef.current);
      pptObjectUrlRef.current = null;
    }
  }, []);

  const revokeVideoUrl = useCallback(() => {
    if (videoObjectUrlRef.current) {
      URL.revokeObjectURL(videoObjectUrlRef.current);
      videoObjectUrlRef.current = null;
    }
  }, []);

  useEffect(() => () => {
    revokeArchUrl();
    revokePdfUrl();
    revokePptUrl();
    revokeVideoUrl();
  }, [revokeArchUrl, revokePdfUrl, revokePptUrl, revokeVideoUrl]);

  useEffect(() => {
    if (activeTab !== "architecture" || !architectureFile?.fileId) return undefined;

    if (IS_MOCK_MODE) {
      return undefined;
    }
    let cancelled = false;
    revokeArchUrl();

    fetchAuthorizedFile(architectureFile.fileId, teamId)
      .then(resolveAuthorizedAsset)
      .then((asset) => {
        if (cancelled) {
          if (asset.kind === "blob") URL.revokeObjectURL(asset.url);
          return;
        }
        if (asset.kind === "blob") {
          archObjectUrlRef.current = asset.url;
          setArchIsPreviewFrame(false);
        } else {
          setArchIsPreviewFrame(true);
        }
        setArchAuthorizedUrl(asset.url);
        setImageStatus("ready");
      })
      .catch(() => {
        if (cancelled) return;
        setImageStatus("error");
      });

    return () => {
      cancelled = true;
    };
  }, [activeTab, architectureFile?.fileId, project?.architectureImageUrl, teamId, imageRetry, revokeArchUrl]);

  // In API mode, fetch the private video through the authenticated backend endpoint
  useEffect(() => {
    if (driveLink || IS_MOCK_MODE || activeTab !== "demo") return undefined;
    if (!demoVideo?.fileId) return undefined;
    let cancelled = false;
    revokeVideoUrl();
    fetchAuthorizedFile(demoVideo.fileId, teamId)
      .then(resolveAuthorizedAsset)
      .then((asset) => {
        if (cancelled) {
          if (asset.kind === "blob") URL.revokeObjectURL(asset.url);
          return;
        }
        if (asset.kind === "preview") {
          setVideoPreviewUrl(asset.url);
          setVideoStatus("ready");
        } else {
          videoObjectUrlRef.current = asset.url;
          setVideoBlobUrl(asset.url);
        }
      })
      .catch((error) => {
        if (cancelled) return;
        setVideoError(error?.message || "Unable to load authorized video stream.");
        setVideoStatus("error");
      });
    return () => {
      cancelled = true;
    };
  }, [driveLink, activeTab, demoVideo?.fileId, teamId, videoRetry, revokeVideoUrl]);

  useEffect(() => {
    if (activeTab !== "documentation" || !documentation?.fileId) return undefined;
    let cancelled = false;
    revokePdfUrl();

    const docMode = shouldUseDrivePreview(documentation) ? { mode: "preview" } : {};
    fetchAuthorizedFile(documentation.fileId, teamId, docMode)
      .then(resolveAuthorizedAsset)
      .then((asset) => {
        if (cancelled) {
          if (asset.kind === "blob") URL.revokeObjectURL(asset.url);
          return;
        }
        if (asset.kind === "blob") {
          pdfObjectUrlRef.current = asset.url;
        }
        setPdfUrl(asset.url);
        setPdfStatus("ready");
      })
      .catch((error) => {
        if (cancelled) return;
        setPdfError(error?.message || "Unable to load the authorized document.");
        setPdfStatus("error");
      });

    return () => {
      cancelled = true;
    };
  }, [activeTab, documentation, teamId, pdfRetry, revokePdfUrl]);

  useEffect(() => {
    if (activeTab !== "presentation" || !presentation?.fileId) return undefined;
    let cancelled = false;
    revokePptUrl();

    const pptMode =
      presentation?.fileId && !String(presentation.fileId).startsWith("local-")
        ? { mode: "preview" }
        : {};
    fetchAuthorizedFile(presentation.fileId, teamId, pptMode)
      .then(resolveAuthorizedAsset)
      .then((asset) => {
        if (cancelled) {
          if (asset.kind === "blob") URL.revokeObjectURL(asset.url);
          return;
        }
        if (asset.kind === "blob") {
          pptObjectUrlRef.current = asset.url;
        }
        setPptUrl(asset.url);
        setPptStatus("ready");
      })
      .catch((error) => {
        if (cancelled) return;
        setPptError(error?.message || "Unable to load the authorized presentation.");
        setPptStatus("error");
      });

    return () => {
      cancelled = true;
    };
  }, [activeTab, presentation?.fileId, teamId, pptRetry, revokePptUrl]);

  const openPdf = () => {
    if (!pdfUrl) return;
    if (downloadOnly) {
      const link = document.createElement("a");
      link.href = pdfUrl;
      link.download = documentation.name || documentation.fileName || "documentation";
      link.click();
      return;
    }
    const newWindow = window.open(pdfUrl, "_blank", "noopener,noreferrer");
    if (!newWindow) {
      const link = document.createElement("a");
      link.href = pdfUrl;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.click();
    }
  };

  const videoSource = IS_MOCK_MODE
    ? demoVideo?.mockSampleVideoUrl
    : videoBlobUrl;

  return (
    <section className="glass-panel overflow-hidden rounded-xl">
      <div className="flex flex-col gap-3 border-b border-blue-400/12 px-4 py-4 sm:px-5 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <div className="section-label">Authorized Media Review</div>
          <h2 className="font-display mt-1 text-base font-semibold text-white">Project Preview</h2>
        </div>
        <div className="flex items-center gap-1.5 rounded-lg border border-blue-400/12 bg-[#060d1e] p-1">
          {TABS.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              onClick={() => setActiveTab(id)}
              className={cn(
                "flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition sm:px-3",
                activeTab === id
                  ? "bg-blue-600/25 text-violet-200 ring-1 ring-purple-400/25"
                  : "text-slate-400 hover:text-slate-100"
              )}
            >
              <Icon className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">{label}</span>
              <span className="sm:hidden">
                {id === "architecture"
                  ? "Diagram"
                  : id === "documentation"
                    ? "Docs"
                    : id === "presentation"
                      ? "PPT"
                      : "Video"}
              </span>
            </button>
          ))}
        </div>
      </div>

      <div className="p-4 sm:p-5">
        <InlineAlert tone="info" className="mb-4">
          <span className="inline-flex items-center gap-1.5 font-semibold">
            <LockKeyhole className="h-3.5 w-3.5" strokeWidth={1.8} aria-hidden="true" />
            Project files
          </span>{" "}
          Demo videos open in Google Drive. Private documents use authorized access.
        </InlineAlert>

        {/* Architecture image */}
        {activeTab === "architecture" && (
          <div>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs font-medium text-slate-300">
                Proposed AI agent architecture diagram
              </p>
              {(archAuthorizedUrl ||
                (project?.architectureImageUrl &&
                  !String(project.architectureImageUrl).startsWith("/api/"))) && (
                <a
                  href={archAuthorizedUrl || project.architectureImageUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="btn-ghost"
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                  Open full size
                </a>
              )}
            </div>
            <div className="relative min-h-[240px] overflow-hidden rounded-xl border border-blue-400/15 bg-[#081226]">
              {imageStatus === "loading" && (
                <div className="absolute inset-0 flex items-center justify-center gap-2 text-xs text-violet-300">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Loading architecture diagram...
                </div>
              )}
              {imageStatus === "empty" ? (
                <div className="flex min-h-[240px] items-center justify-center p-6 text-center text-xs text-slate-400">
                  No architecture diagram associated with this submission.
                </div>
              ) : imageStatus === "error" ? (
                <div className="flex min-h-[240px] flex-col items-center justify-center gap-3 p-6 text-center">
                  <p className="text-sm text-slate-300">Architecture image could not be loaded.</p>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => {
                      setImageRetry((n) => n + 1);
                      setImageStatus("loading");
                    }}
                  >
                    <RefreshCw className="h-4 w-4" />
                    Retry
                  </button>
                </div>
              ) : archIsPreviewFrame && archAuthorizedUrl ? (
                <iframe
                  title="Authorized architecture diagram preview"
                  src={archAuthorizedUrl}
                  className="h-[420px] w-full rounded-xl bg-white"
                />
              ) : (archAuthorizedUrl || project?.architectureImageUrl) ? (
                <img
                  key={`${imageRetry}-${archAuthorizedUrl || ""}`}
                  src={archAuthorizedUrl || project?.architectureImageUrl}
                  alt={`${project?.title || "Project"} architecture diagram`}
                  onLoad={() => setImageStatus("ready")}
                  onError={() => setImageStatus("error")}
                  className={cn(
                    "h-auto w-full object-contain transition-opacity duration-300",
                    imageStatus === "ready" ? "opacity-100" : "opacity-0"
                  )}
                />
              ) : null}
            </div>
            {project?.architectureCaption && (
              <p className="mt-2.5 text-[11px] text-slate-500">{project.architectureCaption}</p>
            )}
          </div>
        )}

        {/* Documentation */}
        {activeTab === "documentation" && (
          <div>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-0">
                <p className="truncate text-xs font-medium text-slate-200">
                  {documentation?.fileName || documentation?.name || "Project documentation"}
                </p>
                <p className="mt-0.5 text-[11px] text-slate-500">
                  {documentation?.sizeLabel || "Document"}
                </p>
              </div>
              <button
                type="button"
                onClick={openPdf}
                disabled={pdfStatus !== "ready"}
                className="btn-secondary"
              >
                <ExternalLink className="h-3.5 w-3.5" />
                {downloadOnly ? "Download file" : "Open document"}
              </button>
            </div>
            {pdfStatus === "loading" && (
              <div className="flex min-h-[340px] flex-col items-center justify-center gap-2 rounded-xl border border-blue-400/15 bg-[#081226] text-xs text-violet-300">
                <Loader2 className="h-5 w-5 animate-spin" />
                Requesting authorized document...
              </div>
            )}
            {pdfStatus === "error" && (
              <div className="flex min-h-[340px] flex-col items-center justify-center gap-3 rounded-xl border border-rose-400/20 bg-rose-500/5 p-6 text-center">
                <p className="text-sm font-medium text-rose-200">Document access failed</p>
                <p className="max-w-md text-xs text-slate-400">{pdfError}</p>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => { setPdfStatus("loading"); setPdfRetry((n) => n + 1); }}
                >
                  <RefreshCw className="h-4 w-4" />
                  Retry access
                </button>
              </div>
            )}
            {pdfStatus === "ready" && pdfUrl && !downloadOnly && (
              <iframe
                title="Authorized project documentation preview"
                src={pdfUrl}
                className="h-[420px] w-full rounded-xl border border-blue-400/15 bg-white"
              />
            )}
            {!documentation?.fileId && pdfStatus === "idle" && (
              <div className="flex min-h-[220px] items-center justify-center rounded-xl border border-blue-400/15 bg-[#081226] text-xs text-slate-400">
                No documentation file associated with this submission.
              </div>
            )}
          </div>
        )}

        {/* PPT / Presentation */}
        {activeTab === "presentation" && (
          <div>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-0">
                <p className="truncate text-xs font-medium text-slate-200">
                  {presentation?.fileName || "Project presentation (PPT)"}
                </p>
                <p className="mt-0.5 text-[11px] text-slate-500">
                  {presentation?.sizeLabel || "Presentation file"}
                </p>
              </div>
              {pptUrl && (
                <a
                  href={pptUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="btn-secondary"
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                  Open Presentation
                </a>
              )}
            </div>
            {pptStatus === "loading" && (
              <div className="flex min-h-[340px] flex-col items-center justify-center gap-2 rounded-xl border border-blue-400/15 bg-[#081226] text-xs text-violet-300">
                <Loader2 className="h-5 w-5 animate-spin" />
                Requesting authorized presentation...
              </div>
            )}
            {pptStatus === "error" && (
              <div className="flex min-h-[340px] flex-col items-center justify-center gap-3 rounded-xl border border-rose-400/20 bg-rose-500/5 p-6 text-center">
                <p className="text-sm font-medium text-rose-200">Presentation access failed</p>
                <p className="max-w-md text-xs text-slate-400">{pptError}</p>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => { setPptStatus("loading"); setPptRetry((n) => n + 1); }}
                >
                  <RefreshCw className="h-4 w-4" />
                  Retry access
                </button>
              </div>
            )}
            {pptStatus === "ready" && pptUrl && (
              <iframe
                title="Authorized project presentation preview"
                src={pptUrl}
                className="h-[420px] w-full rounded-xl border border-blue-400/15 bg-white"
              />
            )}
            {!presentation?.fileId && pptStatus === "idle" && (
              <div className="flex min-h-[220px] items-center justify-center rounded-xl border border-blue-400/15 bg-[#081226] text-xs text-slate-400">
                No presentation file associated with this submission.
              </div>
            )}
          </div>
        )}

        {/* Demonstration video */}
        {activeTab === "demo" && (() => {
          if (driveLink) return <DriveDemo url={driveLink} />;
          const externalDemoUrl =
            getDemoVideoExternalUrl(project) || safeWebUrl(videoPreviewUrl);
          const demoStatus = getDemoVideoStatusLabel(project);
          return (
            <div>
              <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-xs font-medium text-slate-200">
                    {demoVideo?.fileName || "Project demonstration"} · {demoStatus}
                  </p>
                  <p className="mt-0.5 text-[11px] text-slate-500">
                    Duration: {demoVideo?.durationLabel || "—"} ·{" "}
                    {project?.demoVideoAccessVerified === true || demoVideo?.accessVerified === true
                      ? "Verified copy in organizer Google Drive"
                      : "Reviewers need Viewer access in Google Drive (not automatically verified)"}
                  </p>
                  {externalDemoUrl && (
                    <p
                      className="mt-1 truncate font-mono text-[11px] text-violet-300/90"
                      title={externalDemoUrl}
                    >
                      {safeWebUrl(project?.demoVideoUrl) || externalDemoUrl}
                    </p>
                  )}
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {externalDemoUrl && (
                    <a
                      href={externalDemoUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="btn-secondary"
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                      Open Demo Video
                    </a>
                  )}
                  <button
                    type="button"
                    onClick={() => {
                      setVideoStatus("loading");
                      setVideoRetry((n) => n + 1);
                    }}
                    className="btn-ghost"
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                    Reload stream
                  </button>
                </div>
              </div>

              {IS_MOCK_MODE && (
                <p className="mb-2.5 text-[11px] text-amber-200/80">
                  Preview mode uses a sample video clip to demonstrate the embedded player.
                </p>
              )}

              <div className="relative overflow-hidden rounded-xl border border-blue-400/15 bg-black">
                {videoStatus === "loading" && (
                  <div className="absolute inset-0 z-10 flex items-center justify-center gap-2 bg-[#050a16]/85 text-xs text-violet-300">
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Preparing authorized video preview...
                  </div>
                )}
                {videoPreviewUrl ? (
                  <iframe
                    title="Authorized demonstration video preview"
                    src={videoPreviewUrl}
                    allow="autoplay; fullscreen"
                    className="aspect-video w-full border-0 bg-black"
                  />
                ) : videoSource ? (
                  <video
                    key={`${videoRetry}-${videoSource}`}
                    controls
                    playsInline
                    preload="metadata"
                    className="aspect-video w-full bg-black"
                    onCanPlay={() => setVideoStatus("ready")}
                    onLoadedData={() => setVideoStatus("ready")}
                    onError={() => setVideoStatus("error")}
                  >
                    <source src={videoSource} type="video/mp4" />
                    Your browser does not support the embedded video player.
                  </video>
                ) : (
                  <div className="flex aspect-video flex-col items-center justify-center gap-2 px-4 text-center text-xs text-slate-400">
                    <PlayCircle className="h-10 w-10 text-slate-500" />
                    <p>No Google Drive demo video link submitted for this team yet.</p>
                  </div>
                )}
                {videoStatus === "error" && videoSource && (
                  <div className="absolute inset-0 z-20 flex flex-col items-center justify-center gap-3 bg-[#050a16]/92 p-6 text-center">
                    <p className="text-sm font-medium text-rose-200">Video stream unavailable</p>
                    <p className="max-w-md text-xs text-slate-400">
                      {videoError ||
                        "The authorized stream could not be played. Verify access permissions or open the link directly in Google Drive."}
                    </p>
                    <div className="flex flex-wrap justify-center gap-2">
                      {externalDemoUrl && (
                        <a
                          href={externalDemoUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="btn-primary"
                        >
                          <ExternalLink className="h-4 w-4" />
                          Open Demo Video
                        </a>
                      )}
                      <button
                        type="button"
                        className="btn-secondary"
                        onClick={() => {
                          setVideoStatus("loading");
                          setVideoRetry((n) => n + 1);
                        }}
                      >
                        <RefreshCw className="h-4 w-4" />
                        Retry stream
                      </button>
                    </div>
                  </div>
                )}
              </div>
            </div>
          );
        })()}
      </div>
    </section>
  );
}
