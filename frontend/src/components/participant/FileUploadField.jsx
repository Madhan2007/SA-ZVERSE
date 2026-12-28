import { FileCheck2, UploadCloud } from 'lucide-react'

function FileUploadField({
  id,
  label,
  description,
  optional = true,
  accept,
  multiple = false,
  files,
  onChange,
  error,
}) {
  const selectedFiles = multiple ? files || [] : files ? [files] : []
  const describedBy = error ? `${id}-error` : `${id}-help`

  return (
    <div className="min-w-0">
      <label htmlFor={id} className="block text-sm font-semibold text-[#312E81]">
        {label}
        {optional && <span className="ml-2 text-xs font-medium text-slate-500">Optional</span>}
      </label>
      <div className="mt-2 rounded-2xl border-2 border-dashed border-[#C4B5FD] bg-gradient-to-br from-[#F5F3FF] via-white to-[#E0F7FA]/70 p-4 transition duration-200 hover:border-[#06B6D4] hover:shadow-[0_8px_24px_rgba(6,182,212,0.1)]">
        <div className="mb-3 flex items-center gap-3">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-white text-[#7C3AED] shadow-sm ring-1 ring-[#DDD6FE]">
            <UploadCloud size={20} aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <p className="text-sm font-semibold text-[#312E81]">Choose a file to upload</p>
            <p id={`${id}-help`} className="mt-0.5 text-xs leading-5 text-slate-500">
              {description}
            </p>
          </div>
        </div>
        <input
          id={id}
          type="file"
          accept={accept}
          multiple={multiple}
          onChange={(event) => {
            const selected = Array.from(event.target.files || [])
            onChange(multiple ? selected : selected[0] || null)
          }}
          aria-describedby={describedBy}
          aria-invalid={Boolean(error)}
          className="block w-full cursor-pointer text-xs text-slate-600 file:mr-3 file:cursor-pointer file:rounded-lg file:border-0 file:bg-white file:px-3 file:py-2 file:text-xs file:font-semibold file:text-[#5B21B6] file:shadow-sm file:ring-1 file:ring-[#DDD6FE] hover:file:bg-[#F5F3FF] focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#F3E8FF]"
        />
      </div>
      {selectedFiles.length > 0 && (
        <ul className="mt-2 space-y-1">
          {selectedFiles.map((file) => (
            <li key={`${file.name}-${file.lastModified}`} className="flex items-center gap-2 rounded-lg border border-[#A5F3FC] bg-[#F0FDFF] px-3 py-2 text-xs font-medium text-[#164E63]">
              <FileCheck2 size={14} className="shrink-0 text-[#0891B2]" aria-hidden="true" />
              <span className="truncate">{file.name}</span>
            </li>
          ))}
        </ul>
      )}
      {error && (
        <p id={`${id}-error`} className="mt-2 text-xs font-medium text-rose-700" role="alert">
          {error}
        </p>
      )}
    </div>
  )
}

export default FileUploadField
