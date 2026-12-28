import { useEffect, useMemo, useState } from "react";

import {
  AlertCircle,
  CheckCircle2,
  ClipboardCheck,
  Info,
  LockKeyhole,
  Save,
  Send,
  ShieldAlert,
  UnlockKeyhole,
} from "lucide-react";

import { formatDateTime } from "../../utils/evaluatorFormat";
import { cn } from "../../utils/cn";
import { Modal, StatusBadge } from "./EvaluatorUI";

export default function EvaluationRubric({
  rubric,
  evaluation,
  saving = false,
  finalizing = false,
  correctionPending = false,
  requestingCorrection = false,
  correctionApproved = false,
  onSaveDraft,
  onFinalize,
  onRequestCorrection,
}) {
  const criteria = rubric?.criteria || [];

  const evaluationStatus = String(
    evaluation?.status || "NOT_STARTED"
  ).toUpperCase();

  const isCorrectionRequested =
    evaluationStatus === "CORRECTION_REQUESTED";

  const isFinalized =
    (evaluationStatus === "FINALIZED" || isCorrectionRequested) &&
    !correctionApproved;

  const effectiveCorrectionPending =
    correctionPending || isCorrectionRequested;

  const editable = !isFinalized;

  const [scores, setScores] = useState({});
  const [comments, setComments] = useState("");

  const [touched, setTouched] = useState({});

  const [confirmOpen, setConfirmOpen] = useState(false);
  const [correctionModalOpen, setCorrectionModalOpen] = useState(false);

  const [correctionReason, setCorrectionReason] = useState("");
  const [correctionError, setCorrectionError] = useState("");

  const [actionError, setActionError] = useState("");
  const [actionSuccess, setActionSuccess] = useState("");

  // Initialize evaluation data
  useEffect(() => {
    const initialScores = {};

    criteria.forEach((criterion) => {
      initialScores[criterion.id] =
        evaluation?.scores?.[criterion.id] ?? "";
    });

    setScores(initialScores);
    setComments(evaluation?.comments || "");
    setTouched({});
    setActionError("");
    setActionSuccess("");
  }, [
    evaluation?.id,
    evaluation?.updatedAt,
    evaluation?.finalizedAt,
    rubric?.criteria,
  ]);

  // Calculate maximum marks
  const maxTotal = useMemo(() => {
    return criteria.reduce(
      (sum, criterion) =>
        sum + Number(criterion.maxMarks || 0),
      0
    );
  }, [criteria]);

  // Validate marks
  const errors = useMemo(() => {
    const result = {};

    criteria.forEach((criterion) => {
      const raw = scores[criterion.id];
      const max = Number(criterion.maxMarks);

      if (raw === "" || raw == null) {
        result[criterion.id] =
          "Enter marks for this criterion.";
        return;
      }

      const value = Number(raw);

      if (!Number.isFinite(value)) {
        result[criterion.id] =
          "Enter a valid number.";
      } else if (value < 0) {
        result[criterion.id] =
          "Marks cannot be negative.";
      } else if (value > max) {
        result[criterion.id] =
          `Cannot exceed ${max} marks.`;
      }
    });

    return result;
  }, [criteria, scores]);

  // Calculate total
  const totalMarks = useMemo(() => {
    return criteria.reduce((sum, criterion) => {
      const value = Number(scores[criterion.id]);

      if (
        errors[criterion.id] ||
        !Number.isFinite(value)
      ) {
        return sum;
      }

      return sum + value;
    }, 0);
  }, [criteria, scores, errors]);

  const scoredCount = criteria.filter(
    (criterion) =>
      scores[criterion.id] !== "" &&
      scores[criterion.id] != null &&
      !errors[criterion.id]
  ).length;

  const hasErrors = Object.keys(errors).length > 0;

  const allScored =
    criteria.length > 0 &&
    scoredCount === criteria.length;

  // Handle marks input
  const handleScoreChange = (criterion, rawValue) => {
    if (!editable) return;

    if (
      rawValue !== "" &&
      !/^\d*\.?\d*$/.test(rawValue)
    ) {
      return;
    }

    setScores((previous) => ({
      ...previous,
      [criterion.id]: rawValue,
    }));

    setTouched((previous) => ({
      ...previous,
      [criterion.id]: true,
    }));

    setActionError("");
    setActionSuccess("");
  };

  // Handle comments
  const handleCommentsChange = (value) => {
    if (!editable) return;

    setComments(value);

    setActionError("");
    setActionSuccess("");
  };

  // Build payload
  const buildPayload = () => ({
    scores: Object.fromEntries(
      criteria.map((criterion) => [
        criterion.id,
        scores[criterion.id] === ""
          ? null
          : Number(scores[criterion.id]),
      ])
    ),

    comments: comments.trim(),

    totalMarks,
    maxMarks: maxTotal,

    rubricStatus: rubric?.status,
  });

  // Save draft
  const handleSaveDraft = async () => {
    setActionError("");
    setActionSuccess("");

    if (!editable) {
      setActionError(
        "This evaluation is locked."
      );
      return;
    }

    if (hasErrors) {
      setTouched(
        Object.fromEntries(
          criteria.map((criterion) => [
            criterion.id,
            true,
          ])
        )
      );

      setActionError(
        "Please correct the highlighted marks before saving."
      );

      return;
    }

    try {
      if (!onSaveDraft) {
        throw new Error(
          "Save Draft service is not configured."
        );
      }

      await onSaveDraft(buildPayload());

      setActionSuccess(
        "Draft saved successfully."
      );
    } catch (error) {
      setActionError(
        error?.message || "Could not save draft."
      );
    }
  };

  // Finalize evaluation
  const handleConfirmFinalize = async () => {
    setActionError("");

    if (!allScored) {
      setTouched(
        Object.fromEntries(
          criteria.map((criterion) => [
            criterion.id,
            true,
          ])
        )
      );

      setConfirmOpen(false);

      setActionError(
        "Every criterion must have valid marks before finalization."
      );

      return;
    }

    try {
      if (!onFinalize) {
        throw new Error(
          "Finalization service is not configured."
        );
      }

      await onFinalize(buildPayload());

      setConfirmOpen(false);

      setActionSuccess(
        "Evaluation finalized and locked."
      );
    } catch (error) {
      setConfirmOpen(false);

      setActionError(
        error?.message || "Could not finalize evaluation."
      );
    }
  };

  // Request correction
  const handleCorrectionRequest = async () => {
    if (correctionReason.trim().length < 10) {
      setCorrectionError(
        "Please provide a reason of at least 10 characters."
      );

      return;
    }

    try {
      if (!onRequestCorrection) {
        throw new Error(
          "Correction request service is not configured."
        );
      }

      await onRequestCorrection(
        correctionReason.trim()
      );

      setCorrectionModalOpen(false);
      setCorrectionReason("");
      setCorrectionError("");

      setActionSuccess(
        "Correction request submitted for admin authorization."
      );
    } catch (error) {
      setCorrectionError(
        error?.message ||
          "Could not submit correction request."
      );
    }
  };

  return (
    <section className="glass-panel overflow-hidden rounded-xl">

      {/* HEADER */}

      <div className="flex flex-col gap-3 border-b border-blue-400/12 px-4 py-4 sm:px-5 lg:flex-row lg:items-center lg:justify-between">

        <div>
          <div className="section-label">
            Level 1 · Technical Evaluation
          </div>

          <h2 className="font-display mt-1 text-base font-semibold text-white">
            Evaluation Rubric
          </h2>

          <p className="mt-1 text-xs text-slate-400">
            Enter marks digitally for each evaluation criterion.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">

          <StatusBadge
            tone={
              rubric?.status === "APPROVED"
                ? "success"
                : "warning"
            }
            label={
              rubric?.status === "APPROVED"
                ? "Approved Rubric"
                : "Proposed Rubric"
            }
          />

          <span className="rounded-lg border border-purple-400/20 bg-violet-500/8 px-2.5 py-1 text-[11px] font-medium text-violet-200">
            Max: {maxTotal} marks
          </span>

        </div>
      </div>

      <div className="space-y-4 p-4 sm:p-5">

        {/* RUBRIC NOTICE */}

        {rubric?.notice && (
          <div className="flex items-start gap-2.5 rounded-xl border border-amber-400/25 bg-amber-500/8 px-3.5 py-3 text-xs text-amber-100">

            <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" />

            <p className="leading-relaxed">
              {rubric.notice}
            </p>

          </div>
        )}

        {/* FINALIZED / CORRECTION REQUESTED NOTICE */}

        {isFinalized && (
          <div className="flex flex-col gap-2 rounded-xl border border-emerald-400/25 bg-emerald-500/8 px-3.5 py-3 text-xs text-emerald-100 sm:flex-row sm:items-center sm:justify-between">

            <div className="space-y-1">
              <div className="flex items-center gap-2 font-medium">

                <LockKeyhole className="h-4 w-4 text-emerald-300" />

                {isCorrectionRequested
                  ? "Correction request pending admin approval · Editing locked"
                  : "Evaluation finalized · Editing locked"}

              </div>
              {isCorrectionRequested && evaluation?.correctionReason && (
                <p className="text-[11px] text-amber-200/90">
                  Requested reason: {evaluation.correctionReason}
                </p>
              )}
            </div>

            <button
              type="button"
              onClick={() =>
                setCorrectionModalOpen(true)
              }
              disabled={
                effectiveCorrectionPending ||
                requestingCorrection
              }
              className="btn-secondary px-3 py-1.5 text-xs"
            >

              <UnlockKeyhole className="h-3.5 w-3.5" />

              {requestingCorrection
                ? "Submitting request..."
                : effectiveCorrectionPending
                  ? "Pending Admin Approval"
                  : "Request Authorized Correction"}

            </button>

          </div>
        )}

        {/* ERRORS */}

        {actionError && (
          <div className="flex items-start gap-2 rounded-lg border border-rose-400/25 bg-rose-500/10 px-3 py-2.5 text-xs text-rose-200">

            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />

            <span>{actionError}</span>

          </div>
        )}

        {/* SUCCESS */}

        {actionSuccess && (
          <div className="flex items-start gap-2 rounded-lg border border-emerald-400/25 bg-emerald-500/10 px-3 py-2.5 text-xs text-emerald-200">

            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />

            <span>{actionSuccess}</span>

          </div>
        )}

        {/* CRITERIA */}

        <div className="space-y-2.5">

          {criteria.length === 0 ? (

            <p className="rounded-xl border border-blue-400/12 p-6 text-center text-xs text-slate-400">
              No evaluation criteria received from backend.
            </p>

          ) : (

            criteria.map((criterion, index) => {

              const value =
                scores[criterion.id] ?? "";

              const showError =
                Boolean(
                  touched[criterion.id] &&
                  errors[criterion.id]
                );

              return (

                <div
                  key={criterion.id}
                  className={cn(
                    "rounded-xl border p-3.5 transition sm:p-4",

                    showError
                      ? "border-rose-400/35 bg-rose-500/5"
                      : "border-blue-400/12 bg-white/[0.015]"
                  )}
                >

                  <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">

                    <div className="min-w-0 flex-1">

                      <div className="flex items-center gap-2">

                        <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-md border border-blue-400/20 bg-blue-500/10 text-[10px] font-semibold text-violet-300">
                          {index + 1}
                        </span>

                        <label
                          htmlFor={`criterion-${criterion.id}`}
                          className="text-sm font-medium text-slate-100"
                        >
                          {criterion.label}
                        </label>

                      </div>

                      {criterion.description && (
                        <p className="mt-1.5 pl-7 text-[11px] leading-relaxed text-slate-400">
                          {criterion.description}
                        </p>
                      )}

                    </div>

                    <div className="flex items-center gap-2 sm:ml-4 sm:shrink-0">

                      <div className="relative w-28">

                        <input
                          id={`criterion-${criterion.id}`}
                          type="number"
                          inputMode="decimal"
                          min="0"
                          max={criterion.maxMarks}
                          step="any"
                          value={value}
                          disabled={!editable || saving || finalizing}
                          onChange={(event) =>
                            handleScoreChange(
                              criterion,
                              event.target.value
                            )
                          }
                          onBlur={() =>
                            setTouched((previous) => ({
                              ...previous,
                              [criterion.id]: true,
                            }))
                          }
                          className={cn(
                            "input-field pr-9 text-right font-mono tabular-nums",

                            !editable &&
                              "cursor-not-allowed opacity-60",

                            showError &&
                              "!border-rose-400/60"
                          )}
                          aria-invalid={Boolean(
                            errors[criterion.id]
                          )}
                          aria-describedby={
                            showError
                              ? `criterion-error-${criterion.id}`
                              : undefined
                          }
                        />

                        <span className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-[10px] text-slate-500">
                          /{criterion.maxMarks}
                        </span>

                      </div>

                      <span className="hidden text-[11px] text-slate-500 sm:inline">
                        max {criterion.maxMarks}
                      </span>

                    </div>

                  </div>

                  {showError && (
                    <p
                      id={`criterion-error-${criterion.id}`}
                      className="mt-2 pl-7 text-[11px] text-rose-300"
                    >
                      {errors[criterion.id]}
                    </p>
                  )}

                </div>

              );
            })

          )}

        </div>

        {/* TOTAL AND COMMENTS */}

        <div className="grid gap-4 lg:grid-cols-[280px_1fr]">

          <div className="rounded-xl border border-purple-400/25 bg-gradient-to-br from-blue-600/15 to-violet-500/5 p-4">

            <p className="text-[11px] font-semibold uppercase tracking-[0.1em] text-violet-300">
              Calculated Level 1 Total
            </p>

            <div className="mt-2 flex items-baseline gap-1.5">

              <span className="font-display text-3xl font-bold text-white">
                {totalMarks}
              </span>

              <span className="text-sm text-slate-400">
                / {maxTotal}
              </span>

            </div>

            <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">

              <div
                className="h-full rounded-full bg-gradient-to-r from-blue-500 to-purple-400 transition-all duration-300"
                style={{
                  width: `${
                    maxTotal
                      ? Math.min(
                          100,
                          (totalMarks / maxTotal) * 100
                        )
                      : 0
                  }%`,
                }}
              />

            </div>

            <p className="mt-2.5 text-[11px] text-slate-400">
              {scoredCount} / {criteria.length} criteria scored
            </p>

          </div>

          <div>

            <label
              htmlFor="evaluation-comments"
              className="mb-1.5 block text-xs font-medium text-slate-300"
            >
              Evaluator Comments{" "}
              <span className="text-slate-500">
                (optional)
              </span>
            </label>

            <textarea
              id="evaluation-comments"
              rows={5}
              value={comments}
              disabled={!editable || saving || finalizing}
              onChange={(event) =>
                handleCommentsChange(event.target.value)
              }
              placeholder="Add observations on strengths, gaps, and recommendations..."
              className={cn(
                "input-field resize-y leading-relaxed",
                !editable && "cursor-not-allowed opacity-60"
              )}
            />

          </div>

        </div>

        {/* ACTION BUTTONS */}

        {editable && (

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-blue-400/12 pt-4">

            <p className="text-[11px] text-slate-500">
              Drafts can be revised. Finalization locks the evaluation.
            </p>

            <div className="flex flex-wrap items-center gap-2">

              <button
                type="button"
                onClick={handleSaveDraft}
                disabled={saving || finalizing}
                className="btn-secondary"
              >

                <Save className="h-4 w-4" />

                {saving
                  ? "Saving..."
                  : "Save Draft"}

              </button>

              <button
                type="button"
                onClick={() => setConfirmOpen(true)}
                disabled={saving || finalizing}
                className="btn-primary"
              >

                <Send className="h-4 w-4" />

                {finalizing
                  ? "Finalizing..."
                  : "Finalize Evaluation"}

              </button>

            </div>

          </div>

        )}

        {/* METADATA */}

        <div className="grid gap-2 rounded-xl border border-blue-400/10 bg-[#060d1e]/70 p-3.5 text-[11px] text-slate-400 sm:grid-cols-2 lg:grid-cols-4">

          <div>
            <p className="text-slate-500">Evaluator</p>
            <p className="mt-0.5 font-medium text-slate-200">
              {evaluation?.evaluatorName || "Not yet recorded"}
            </p>
          </div>

          <div>
            <p className="text-slate-500">Evaluator ID</p>
            <p className="mt-0.5 font-mono text-slate-200">
              {evaluation?.evaluatorId || "—"}
            </p>
          </div>

          <div>
            <p className="text-slate-500">Last updated</p>
            <p className="mt-0.5 text-slate-200">
              {formatDateTime(evaluation?.updatedAt)}
            </p>
          </div>

          <div>
            <p className="text-slate-500">Finalized at</p>
            <p className="mt-0.5 text-slate-200">
              {formatDateTime(evaluation?.finalizedAt)}
            </p>
          </div>

        </div>

      </div>

      {/* FINALIZATION MODAL */}

      <Modal
        open={confirmOpen}
        onClose={() => setConfirmOpen(false)}
        title="Finalize Level 1 Evaluation"
        subtitle="This action locks the evaluation for editing."
        footer={

          <>

            <button
              type="button"
              className="btn-secondary"
              onClick={() => setConfirmOpen(false)}
            >
              Cancel
            </button>

            <button
              type="button"
              className="btn-primary"
              onClick={handleConfirmFinalize}
              disabled={finalizing}
            >

              <ClipboardCheck className="h-4 w-4" />

              {finalizing
                ? "Finalizing..."
                : "Confirm Finalization"}

            </button>

          </>

        }
      >

        <div className="space-y-3 text-sm text-slate-300">

          <div className="flex items-start gap-2.5 rounded-xl border border-amber-400/25 bg-amber-500/8 p-3 text-xs text-amber-100">

            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />

            <p>
              Once finalized, marks cannot be edited unless an authorized correction is approved by Admin.
            </p>

          </div>

          <p>
            Total score:{" "}
            <span className="font-display font-semibold text-violet-300">
              {totalMarks} / {maxTotal}
            </span>{" "}
            across {criteria.length} criteria.
          </p>

        </div>

      </Modal>

      {/* CORRECTION REQUEST MODAL */}

      <Modal
        open={correctionModalOpen}
        onClose={() => setCorrectionModalOpen(false)}
        title="Request Authorized Correction"
        subtitle="Editing remains locked until the request is approved by Admin."
        footer={

          <>

            <button
              type="button"
              className="btn-secondary"
              onClick={() => setCorrectionModalOpen(false)}
            >
              Cancel
            </button>

            <button
              type="button"
              className="btn-primary"
              onClick={handleCorrectionRequest}
              disabled={requestingCorrection}
            >
              Submit Request
            </button>

          </>

        }
      >

        <div>

          <label
            htmlFor="correction-reason"
            className="mb-1.5 block text-xs font-medium text-slate-300"
          >
            Reason for correction request{" "}
            <span className="text-rose-400">*</span>
          </label>

          <textarea
            id="correction-reason"
            rows={4}
            value={correctionReason}
            onChange={(event) => {
              setCorrectionReason(event.target.value);
              setCorrectionError("");
            }}
            placeholder="Describe why a correction is required..."
            className="input-field resize-y"
          />

          {correctionError && (
            <p className="mt-1.5 text-xs text-rose-300">
              {correctionError}
            </p>
          )}

        </div>

      </Modal>

    </section>
  );
}