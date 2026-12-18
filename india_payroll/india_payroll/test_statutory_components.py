# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

import frappe
from hrms.tests.utils import HRMSTestSuite

from india_payroll.india_payroll import epf, esi, lwf, professional_tax
from india_payroll.india_payroll.company_settings import MULTI_COMPANY_FIELD
from india_payroll.india_payroll.employer_contributions import get_components_left_out_of_offer
from india_payroll.india_payroll.statutory_components import (
	DEDUCTION,
	EMPLOYER_CONTRIBUTION,
	STATUTORY_COMPONENTS,
	get_statutory_component,
)
from india_payroll.install import (
	create_epf_components,
	create_esi_components,
	create_lwf_component,
	create_professional_tax_component,
	get_custom_fields,
)

# one site-owned component per statutory row, as a site with its own names has
_SITE_COMPONENTS = {
	"professional_tax": "Site Profession Tax",
	"esi_employee": "Site ESIC",
	"esi_employer": "Site Employer ESIC",
	"lwf": "Site Welfare Fund",
	"epf_employee": "Site Employee PF",
	"vpf": "Site Employee VPF",
	"epf_employer": "Site Employer PF",
	"eps": "Site Employer Pension",
	"edli": "Site EDLI",
	"epf_admin": "Site PF Admin",
}

_EPF_CONFIG = {"epf_applicable": 1, "start_date": "2026-04-01", "end_date": "2026-04-30"}


class TestStatutoryComponents(HRMSTestSuite):
	def setUp(self):
		create_professional_tax_component()
		create_esi_components()
		create_lwf_component()
		create_epf_components()
		for component_key, site_component in _SITE_COMPONENTS.items():
			self._ensure_component(site_component, STATUTORY_COMPONENTS[component_key].component_type)

	def tearDown(self):
		frappe.db.rollback()
		frappe.clear_cache(doctype="Payroll Settings")

	def _ensure_component(self, component_name: str, component_type: str) -> None:
		if frappe.db.exists("Salary Component", component_name):
			return
		frappe.get_doc(
			{
				"doctype": "Salary Component",
				"salary_component": component_name,
				"salary_component_abbr": "".join(word[0] for word in component_name.split()) + "T",
				"type": component_type,
			}
		).insert()

	def _choose(self, component_by_key: dict):
		"""Save Payroll Settings with these components, all four statutes on."""
		settings = frappe.get_doc("Payroll Settings")
		settings.update({"enable_professional_tax": 1, "enable_esic": 1, "enable_lwf": 1, "enable_epf": 1})
		settings.set(MULTI_COMPANY_FIELD, 0)
		for component_key, component in STATUTORY_COMPONENTS.items():
			settings.set(component.fieldname, component_by_key.get(component_key))
		settings.flags.ignore_permissions = True
		settings.save()
		frappe.clear_cache(doctype="Payroll Settings")
		return settings

	def _deduction_components(self, salary_slip) -> list[str]:
		return [deduction.salary_component for deduction in salary_slip.deductions]

	def test_every_row_has_a_settings_field(self):
		settings_fieldnames = {field["fieldname"] for field in get_custom_fields()["Payroll Settings"]}

		for component in STATUTORY_COMPONENTS.values():
			self.assertIn(component.fieldname, settings_fieldnames)

	def test_empty_setting_uses_the_default_name(self):
		self._choose({})

		self.assertEqual(get_statutory_component("professional_tax"), "Professional Tax")
		self.assertEqual(get_statutory_component("esi_employee"), "Employee State Insurance")
		self.assertEqual(get_statutory_component("esi_employer"), "Employer State Insurance")
		self.assertEqual(get_statutory_component("lwf"), "Labour Welfare Fund")
		self.assertEqual(epf.get_employee_components(), ("Provident Fund", "Voluntary Provident Fund"))
		self.assertEqual(
			epf.get_employer_components(),
			(
				"Employer Provident Fund",
				"Employer Pension Scheme",
				"Employees Deposit Linked Insurance",
				"EPF Admin Charges",
			),
		)
		self.assertEqual(
			get_components_left_out_of_offer(), ("Employees Deposit Linked Insurance", "EPF Admin Charges")
		)

	def test_chosen_component_replaces_the_default(self):
		self._choose(_SITE_COMPONENTS)

		for component_key, site_component in _SITE_COMPONENTS.items():
			self.assertEqual(get_statutory_component(component_key), site_component)

	def test_deductions_are_written_to_the_chosen_components(self):
		self._choose(_SITE_COMPONENTS)
		salary_slip = frappe.new_doc("Salary Slip")

		professional_tax._update_pt_in_salary_slip(salary_slip, 200)
		esi._update_esi_in_salary_slip(salary_slip, frappe._dict(employee=150.0))
		lwf._update_lwf_in_salary_slip(salary_slip, 25.0)
		epf._apply_epf_components(salary_slip, employee_epf=1_800, vpf=500)

		self.assertEqual(
			self._deduction_components(salary_slip),
			[
				_SITE_COMPONENTS["professional_tax"],
				_SITE_COMPONENTS["esi_employee"],
				_SITE_COMPONENTS["lwf"],
				_SITE_COMPONENTS["epf_employee"],
				_SITE_COMPONENTS["vpf"],
			],
		)

	def test_recalculation_replaces_the_row_of_the_chosen_component(self):
		self._choose(_SITE_COMPONENTS)
		salary_slip = frappe.new_doc("Salary Slip")

		for pt_amount in (200, 300):
			professional_tax._update_pt_in_salary_slip(salary_slip, pt_amount)
		epf._apply_epf_components(salary_slip, employee_epf=1_800, vpf=500)
		epf._remove_epf_components(salary_slip)

		self.assertEqual(self._deduction_components(salary_slip), [_SITE_COMPONENTS["professional_tax"]])
		self.assertEqual(salary_slip.deductions[0].amount, 300)

	def test_row_under_the_default_name_stays_when_another_component_is_chosen(self):
		"""A site's own row under a default name is no longer india-payroll's row."""
		self._choose(_SITE_COMPONENTS)
		salary_slip = frappe.new_doc("Salary Slip")
		salary_slip.append("deductions", {"salary_component": "Labour Welfare Fund", "amount": 12})

		lwf._remove_lwf_component(salary_slip)

		self.assertEqual(self._deduction_components(salary_slip), ["Labour Welfare Fund"])

	def test_employer_contributions_are_keyed_by_the_chosen_components(self):
		self._choose(_SITE_COMPONENTS)
		earnings = [frappe._dict(salary_component="Basic", amount=30_000, default_amount=30_000)]

		employer_epf_amounts = epf.get_employer_contributions(earnings, frappe._dict(_EPF_CONFIG))
		employer_esi_amounts = esi.get_employer_contributions(earnings, frappe._dict())

		self.assertEqual(
			set(employer_epf_amounts),
			{_SITE_COMPONENTS[component_key] for component_key in epf.EPF_EMPLOYER_COMPONENT_KEYS},
		)
		self.assertGreater(employer_epf_amounts[_SITE_COMPONENTS["epf_employer"]], 0)
		self.assertEqual(list(employer_esi_amounts), [_SITE_COMPONENTS["esi_employer"]])
		self.assertEqual(
			get_components_left_out_of_offer(), (_SITE_COMPONENTS["edli"], _SITE_COMPONENTS["epf_admin"])
		)

	def test_component_of_the_wrong_type_is_rejected(self):
		self.assertEqual(STATUTORY_COMPONENTS["esi_employer"].component_type, EMPLOYER_CONTRIBUTION)
		self.assertEqual(STATUTORY_COMPONENTS["esi_employee"].component_type, DEDUCTION)

		with self.assertRaises(frappe.ValidationError):
			self._choose({"esi_employee": _SITE_COMPONENTS["esi_employer"]})

	def test_one_component_for_two_rows_is_rejected(self):
		with self.assertRaises(frappe.ValidationError):
			self._choose(
				{"epf_employee": _SITE_COMPONENTS["epf_employee"], "vpf": _SITE_COMPONENTS["epf_employee"]}
			)

	def test_default_name_of_another_row_is_rejected(self):
		"""An empty field still uses its default, so that name is taken."""
		with self.assertRaises(frappe.ValidationError):
			self._choose({"epf_employee": "Voluntary Provident Fund"})
