# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

"""Which Salary Component each statutory row is written to.

Every row has a default name, created at install. Payroll Settings can name
another component, so a site that already runs payroll keeps its own.
"""

import json
from dataclasses import dataclass

import frappe
from frappe import _

from india_payroll.india_payroll.company_settings import STATUTE_TOGGLE_FIELDS

DEDUCTION = "Deduction"
EMPLOYER_CONTRIBUTION = "Employer Contribution"


@dataclass(frozen=True)
class StatutoryComponent:
	key: str
	default_name: str
	component_type: str
	statute: str
	label: str

	@property
	def fieldname(self) -> str:
		return f"{self.key}_component"

	def custom_field(self, insert_after: str) -> dict:
		"""The Payroll Settings field that holds the site's choice for this row."""
		return {
			"fieldname": self.fieldname,
			"label": self.label,
			"fieldtype": "Link",
			"options": "Salary Component",
			"insert_after": insert_after,
			"depends_on": f"eval:doc.{STATUTE_TOGGLE_FIELDS[self.statute]}",
			"link_filters": json.dumps([["Salary Component", "type", "=", self.component_type]]),
			"description": f"Leave empty to use {self.default_name}.",
		}


STATUTORY_COMPONENTS = {
	component.key: component
	for component in (
		StatutoryComponent(
			"professional_tax",
			"Professional Tax",
			DEDUCTION,
			"professional_tax",
			"Professional Tax Component",
		),
		StatutoryComponent(
			"esi_employee", "Employee State Insurance", DEDUCTION, "esic", "Employee ESI Component"
		),
		StatutoryComponent(
			"esi_employer",
			"Employer State Insurance",
			EMPLOYER_CONTRIBUTION,
			"esic",
			"Employer ESI Component",
		),
		StatutoryComponent("lwf", "Labour Welfare Fund", DEDUCTION, "lwf", "LWF Component"),
		StatutoryComponent("epf_employee", "Provident Fund", DEDUCTION, "epf", "Employee EPF Component"),
		StatutoryComponent("vpf", "Voluntary Provident Fund", DEDUCTION, "epf", "VPF Component"),
		StatutoryComponent(
			"epf_employer",
			"Employer Provident Fund",
			EMPLOYER_CONTRIBUTION,
			"epf",
			"Employer EPF Component",
		),
		StatutoryComponent(
			"eps", "Employer Pension Scheme", EMPLOYER_CONTRIBUTION, "epf", "Employer EPS Component"
		),
		StatutoryComponent(
			"edli",
			"Employees Deposit Linked Insurance",
			EMPLOYER_CONTRIBUTION,
			"epf",
			"EDLI Component",
		),
		StatutoryComponent(
			"epf_admin", "EPF Admin Charges", EMPLOYER_CONTRIBUTION, "epf", "EPF Admin Charges Component"
		),
	)
}


def get_statutory_component(key: str) -> str:
	"""Name of the Salary Component in use for a statutory row."""
	component = STATUTORY_COMPONENTS[key]
	settings = frappe.get_cached_doc("Payroll Settings")
	return settings.get(component.fieldname) or component.default_name


def get_statutory_components(*keys: str) -> tuple[str, ...]:
	return tuple(get_statutory_component(key) for key in keys)


def component_setting_field(key: str, insert_after: str) -> dict:
	return STATUTORY_COMPONENTS[key].custom_field(insert_after)


def validate_statutory_components(doc, method=None) -> None:
	"""Payroll Settings: each chosen component has the right type and one row only."""
	label_by_component_name = {}

	for component in STATUTORY_COMPONENTS.values():
		chosen_name = doc.get(component.fieldname)
		if chosen_name:
			_validate_component_type(component, chosen_name)

		# an empty field still takes the default name, so it counts as taken
		name_in_use = chosen_name or component.default_name
		if name_in_use in label_by_component_name:
			frappe.throw(
				_("Salary Component {0} is used for both {1} and {2}. Each needs its own component.").format(
					frappe.bold(name_in_use),
					frappe.bold(_(label_by_component_name[name_in_use])),
					frappe.bold(_(component.label)),
				),
				title=_("Duplicate Statutory Component"),
			)
		label_by_component_name[name_in_use] = component.label


def _validate_component_type(component: StatutoryComponent, chosen_name: str) -> None:
	chosen_type = frappe.get_cached_value("Salary Component", chosen_name, "type")
	if chosen_type == component.component_type:
		return

	frappe.throw(
		_("{0}: Salary Component {1} must be of type {2}, not {3}.").format(
			_(component.label),
			frappe.bold(chosen_name),
			frappe.bold(_(component.component_type)),
			frappe.bold(_(chosen_type)),
		),
		title=_("Wrong Component Type"),
	)
