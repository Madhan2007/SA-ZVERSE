import { DEPARTMENTS, departmentCode } from '../../utils/departments.js'

export default function DepartmentFilter({ rows, value, onChange }) {
  return (
    <select
      aria-label="Filter by department"
      className="input-field min-w-0 py-2 text-xs"
      value={value}
      onChange={(event) => onChange(event.target.value)}
    >
      <option value="ALL">All departments</option>
      {DEPARTMENTS.map((code) => <option key={code} value={code}>{code}</option>)}
      {(value === 'OTHER' || rows.some((row) => !departmentCode(row.department))) && (
        <option value="OTHER">Other / unspecified</option>
      )}
    </select>
  )
}
