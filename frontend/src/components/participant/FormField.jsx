function FormField({ id, label, required = false, helpText, error, children }) {
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="block text-sm font-semibold text-[#312E81]">
        {label}
        {required && <span className="ml-1 text-[#7C3AED]" aria-hidden="true">*</span>}
      </label>
      {children}
      {helpText && (
        <p id={`${id}-help`} className="mt-2 text-xs leading-5 text-slate-500">
          {helpText}
        </p>
      )}
      {error && (
        <p id={`${id}-error`} className="mt-1.5 text-xs font-medium text-rose-700" role="alert">
          {error}
        </p>
      )}
    </div>
  )
}

export const formControlClass =
  'mt-2 block min-h-12 w-full rounded-xl border border-[#C7D2FE] bg-white px-4 py-3 text-sm text-slate-900 shadow-sm outline-none transition duration-200 placeholder:text-slate-400 hover:border-[#A78BFA] focus:border-[#7C3AED] focus:ring-4 focus:ring-[#F3E8FF] aria-invalid:border-rose-300 aria-invalid:focus:border-rose-500 aria-invalid:focus:ring-rose-100 disabled:cursor-not-allowed disabled:border-slate-200 disabled:bg-slate-100'

export default FormField
