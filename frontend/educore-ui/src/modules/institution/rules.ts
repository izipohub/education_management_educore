import { get, post } from "@/core/api/client";

export interface RuleField {
  fieldname: string;
  label: string;
  fieldtype: string;
  description: string | null;
  options: string[] | null;
  value: boolean | number | string;
}

export interface RuleSection {
  section: string;
  label: string;
  owners: string[];
  can_change: boolean;
  fields: RuleField[];
}

/** who opens the university's rules: the Registrar keeps them all, each office its own section (educore.institution.rules) */
export const RULE_ROLES = ["Registrar", "HR Manager", "Bursar", "Finance Officer", "Financial Aid Officer", "Accommodation Officer", "Librarian", "Examinations Officer", "Student Affairs Officer"];

const API = "educore.api.v1.institution_rules";
export const getRules = () => get<{ sections: RuleSection[] }>(`${API}.overview`);
export const saveRules = (values: Record<string, boolean | number | string>) => post<{ sections: RuleSection[] }>(`${API}.save`, { values });
