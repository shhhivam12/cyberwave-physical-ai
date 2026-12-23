// The file's room names are drawing shorthand. These are the same rooms in plain words.
const WORDS = [
  [/^GEN\. DENT\. DTR #(\d+)$/, 'Dental treatment room $1'], [/^OH DTR #(\d+)$/, 'Dental hygiene room $1'], [/^DTR SUPPORT$/, 'Dental support'],
  [/^JAN\.( CL\.)?$/, "Cleaner's cupboard"], [/^TRMT ROOM$/, 'Treatment room'], [/^TRMT RM\. DIRTY PROC\.$/, 'Procedure room'], [/^PHARM\. DISP\.$/, 'Pharmacy'], [/^PHARM\. OFFICE$/, 'Pharmacy office'],
  [/^PEDIATRIC WAITING$/, "Children's waiting room"], [/^PEDIATRIC WTS & MSRS$/, "Children's weighing room"], [/^WTS & MEAS\. ROOM$/, 'Weighing room'], [/^IMMUNIZ'N ROOM$/, 'Vaccination room'],
  [/^RADIOGRAPHIC ROOM$/, 'X-ray room'], [/^OPT\. EXAM \/ OFF\.$/, 'Eye exam room'], [/^W\. (STAFF )?TOILET$/, "Women's toilet"], [/^M\. (STAFF )?TOILET$/, "Men's toilet"],
  [/^INTERACTION STATION$/, 'Consulting room'], [/^ISOLATION INTERACTION STATION$/, 'Isolation consulting room'], [/^PATIENT ADMIN\. RECEPT\.$/, 'Patient reception'], [/^PAT\. \/ STAFF TOILET$/, 'Toilet'],
  [/^PROSTH\. LAB$/, 'Denture lab'], [/^COMM\. ROOM$/, 'Comms room'], [/^CONSULT\.$/, 'Consultation'], [/^SPECIMEN COLL\. LAB$/, 'Specimen lab'], [/^SOIL\. UTL\..*$/, 'Dirty utility room'], [/^SOIL\. LIN\.$|^SL\. LIN\..*$/, 'Used linen'],
  [/^CLEAN U\.$/, 'Clean utility room'], [/^CL\. UTL\. .*$/, 'Kitchenette'], [/^ELEC\. CL\.$/, 'Electrical cupboard'], [/^ELEC\. ROOM$|^ELECTRICAL$/, 'Electrical room'], [/^CONF\. ROOM$/, 'Meeting room'],
  [/^CONF\. \/ GROUP THERAPY$/, 'Group therapy'], [/^DRESS$/, 'Changing room'], [/^CHIEF AERO MED\.$/, 'Chief of medicine'], [/^SCREEN EYE TEST$/, 'Eye test room'], [/^ECG TEST$/, 'ECG test room'], [/^AUDIO$/, 'Hearing test room'],
  [/^HIST\. \/ INTV\.$/, 'Interview room'], [/^PH TECH$/, 'Public health technician'], [/^VEST\.$/, 'Vestibule'], [/^LIBRARY \/ .*$/, 'Library'], [/^HK$/, 'Housekeeping'],
]
const SHORT = { SUPER: 'Supervisor', SEC: 'Secretary', MGR: 'manager', DIR: 'Director', STOR: 'store', STO: 'store', EQUIP: 'equipment', ADMIN: 'Admin', MECH: 'plant', RM: 'room', FAC: 'Facilities', TECH: 'Technical', SYS: 'Systems', CMDR: 'Commander', HAZ: 'Hazard' }
const KEEP = new Set(['ECG', 'QA', 'IS', 'ADP', 'BMET', 'RMO', 'HRD', 'PES', 'MDIS', 'NCOIC', 'DIPC', 'HK', 'BEE'])

export function plain(name) {
  for (const [from, to] of WORDS) if (from.test(name)) return name.replace(from, to)
  const words = name.split(/\s+/).map(w => { const bare = w.replace(/[.#]/g, ''); return SHORT[bare] ?? (KEEP.has(bare) ? bare : bare.toLowerCase()) }).join(' ')
  return words[0].toUpperCase() + words.slice(1)
}
