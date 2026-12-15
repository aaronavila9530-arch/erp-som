# ============================================================
# main.py — API backend ERP-SOM (FASTAPI)
# ============================================================

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from services.availability import StandbyGate, runs_jobs, role
from routers.health import router as health_router

# Conexión SQL
import database

# ============================================================
# Routers
# ============================================================

from routers.empleados import router as empleados_router
from routers.surveyores import router as surveyores_router
from routers.clientes import router as clientes_router
from routers.proveedores import router as proveedores_router
from routers.servicios_md import router as servicios_md_router
from routers.servicios_op import router as servicios_router
from routers.continentes_paises_puertos import router as cpp_router
from routers.version import router as version_router
from routers.cliente_credito import router as cliente_credito_router
from routers.factura import router as factura_router
from routers.invoicing import router as invoicing_router
from routers.billing import router as billing_router
from routers.collections import router as collections_router
from routers.bank_reconciliation import router as bank_reconciliation_router
from routers.incoming_payments import router as incoming_payments_router
from routers.dispute_management import router as dispute_management_router
from routers.dispute_notes import router as dispute_notes_router
from routers.disputa import router as disputa_router
from routers.invoice_to_pay import router as invoice_to_pay_router
from routers.servicio_surveyors_flat_router import router as servicios_surveyors_router

# Accounting
from routers.accounting import router as accounting_router
from routers.accounting_adjustments import router as accounting_adjustments_router
from routers.closing import router as closing_router
from routers.closing_reports import router as closing_reports_router
from routers.closing_status import router as closing_status_router
from routers.accounting_lines import router as accounting_lines_router
from routers.accounting_auxiliaries import router as accounting_auxiliaries_router
from routers.accounting_tax import router as accounting_tax_router
from routers.accounting_workspace import router as accounting_workspace_router
from routers.accounting_legal_library import router as accounting_legal_library_router
from routers.accounting_ai import router as accounting_ai_router
from routers.accounting_financial_statements import router as accounting_financial_statements_router
from routers.accounting_advanced import router as accounting_advanced_router
from routers.fixed_assets import router as fixed_assets_router
from routers.gmail_fiscal import router as gmail_fiscal_router, start_gmail_fiscal_scheduler
from routers.monthly_financial_report import router as monthly_financial_report_router
from routers.tax_scenario_planner import router as tax_scenario_planner_router
from routers.corporate_cards import router as corporate_cards_router
from routers.finance_planning import router as finance_planning_router

from routers.exchange_rate import router as exchange_rate_router

from routers.password_reset import router as password_reset_router
from routers.mobile_auth import router as mobile_auth_router
from routers.user_admin import router as user_admin_router
from routers.notifications import router as notifications_router, start_notification_scheduler
from routers.som_web import router as som_web_router
from routers.tally import router as tally_router
from routers.container_web import router as container_web_router
from routers.certificates_web import router as certificates_web_router
from routers.draft_web import router as draft_web_router
from routers.mci_surveys_web import router as mci_surveys_web_router
from routers.tally_access import router as tally_access_router
from routers.companies import router as companies_router
from routers.masterdata_bank_accounts import router as masterdata_bank_accounts_router
from routers.masterdata_forms import router as masterdata_forms_router

# HHRR
from routers import hr
from routers.hr_ot_log import router as hr_ot_log_router
from routers.payroll import router as payroll_router
from routers.hr_events import router as hr_events_router
from routers.hr_empleados import router as hr_empleados_router
from routers import noticias
from routers.hr_policies import router as hr_policies_router
from routers.hr_salary_calculator import router as hr_salary_calculator_router
from routers.hr_medical_network import router as hr_medical_network_router


# Informes
from routers.reports_ai import router as reports_ai_router
from routers.container_reports import router as container_reports_router
from routers.container_presentation import router as container_presentation_router
from routers.container_presentation_pdf import router as container_presentation_pdf_router
from routers import proyectos_calculo
from routers import vessel_grain_sampling
from routers import status_informes
from routers.vessel_truck_supervision import router as vessel_truck_supervision_router
from routers.draft_survey_router import router as draft_survey_router
from routers.draft_survey_extra_router import router as draft_survey_extra_router
from routers.draft_survey_filters_router import router as draft_survey_filters_router
from routers.draft_survey_unified_router import router as draft_survey_unified_router
from routers.draft_survey_headers_router import router as draft_survey_headers_router
from routers.draft_survey_word_router import router as draft_survey_word_router
from routers.draft_survey_excel_router import router as draft_survey_excel_router
from routers.draft_survey_final_router import router as draft_survey_final_router
from routers.vessel_bunker_reports_router import router as vessel_bunker_reports_router
from routers.vessel_bunker_excel_router import router as vessel_bunker_excel_router
from routers.vessel_bunker_presentation_router import router as vessel_bunker_presentation_router
from routers.vessel_bunker_preview_router import router as vessel_bunker_preview_router
from routers.vessel_cargo_condition_router import router as vessel_cargo_condition_router
from routers.vessel_crane_inspection_router import router as crane_router
from routers.vessel_crane_inspection_reports_router import router as crane_reports_router
from routers.vessel_condition_surveys_router import router as vessel_condition_surveys_router
from routers.port_captancy_reports_router import router as port_captancy_reports_router
from routers.weight_certificates_router import router as weight_certificates_router
from routers.vessel_holds_inspection_certificates_router import router as vessel_holds_inspection_certificates_router
from routers.sampling_certificates_router import router as sampling_certificates_router
from routers.sealing_certificates_router import router as sealing_certificates_router
from routers.lashing_certificates_router import router as lashing_certificates_router
from routers.logra_reports_router import router as logra_reports_router
from routers.logra_web import router as logra_web_router

# Comercial
from routers.comercial import router as comercial_router
from routers.comercial_web import router as comercial_web_router
from routers.comercial_clients_analytics import router as comercial_clients_analytics_router
from routers.comercial_ports_analytics import router as comercial_ports_analytics_router
from routers.comercial_servicios_analytics import router as comercial_servicios_analytics_router
from routers.servicios_precios import router as servicios_precios_router
from routers.cotizaciones import router as cotizaciones_router

#Dashboards
from routers.dashboard_servicios_router import router as dashboard_servicios_router
from routers.dashboard_finanzas_router import router as dashboard_finanzas_router
from routers.dashboard_comercial_router import router as dashboard_comercial_router
from routers.dashboard_informes_router import router as dashboard_informes_router
from routers.portia import router as portia_router
from routers.service_voice import router as service_voice_router


# ============================================================
# CONFIGURACIÓN FASTAPI
# ============================================================
app = FastAPI(
    title="ERP-SOM API",
    version="1.0",
    description="API para Continentes, Países, Puertos y Empleados — ERP SOM"
    
)

# ============================================================
# CORS — Permite que el ERP Tkinter acceda sin restricciones
# ============================================================
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # luego lo puedes restringir
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(StandbyGate)
app.include_router(health_router)

# ============================================================
# DEBUG: IMPRIMIR RUTAS REGISTRADAS EN STARTUP (SOLO /collections)
# ============================================================
@app.on_event("startup")
def _debug_routes_all():
    role()  # Validate deployment configuration before accepting requests.
    if runs_jobs():
        from services.itp_september_close import close_historical_itp
        try:
            close_historical_itp()
        except Exception:
            import logging
            logging.getLogger(__name__).exception('ITP historical closure failed; transaction rolled back')
        start_gmail_fiscal_scheduler()
        start_notification_scheduler()
    print("\n=== TODAS LAS RUTAS REGISTRADAS ===")
    for r in app.router.routes:
        path = getattr(r, "path", "")
        methods = getattr(r, "methods", None)
        print(path, sorted(list(methods)) if methods else [])
    print("=== FIN ===\n")

# ============================================================
# HEALTH CHECK
# ============================================================
@app.get("/")
def home():
    return {"status": "API Online ✔"}

# ============================================================
# ENDPOINT: Continentes
# ============================================================
@app.get("/continentes")
def get_continentes():
    data = database.sql("""
        SELECT nombre
        FROM continente
        ORDER BY nombre;
    """, fetch=True)
    return [row[0] for row in data]

# ============================================================
# ENDPOINT: Países por continente
# ============================================================
@app.get("/paises")
def get_paises(continente: str):
    data = database.sql("""
        SELECT p.nombre
        FROM pais p
        JOIN continente c ON c.id = p.continente_id
        WHERE unaccent(c.nombre) ILIKE unaccent(%s)
        ORDER BY p.nombre;
    """, (continente,), fetch=True)
    return [row[0] for row in data]

# ============================================================
# ENDPOINT: Puertos por país
# ============================================================
@app.get("/puertos")
def get_puertos(pais: str):
    data = database.sql("""
        SELECT pu.nombre
        FROM puerto pu
        JOIN pais pa ON pa.id = pu.pais_id
        WHERE unaccent(pa.nombre) ILIKE unaccent(%s)
        ORDER BY pu.nombre;
    """, (pais,), fetch=True)
    return [row[0] for row in data]

# ============================================================
# Include Routers
# ============================================================

app.include_router(empleados_router)
app.include_router(surveyores_router)
app.include_router(clientes_router)
app.include_router(proveedores_router)
app.include_router(servicios_router)
app.include_router(servicios_md_router)
app.include_router(cpp_router)
app.include_router(version_router)
app.include_router(cliente_credito_router)
app.include_router(factura_router)
app.include_router(invoicing_router)
app.include_router(billing_router)
app.include_router(collections_router)
app.include_router(bank_reconciliation_router)
app.include_router(incoming_payments_router)
app.include_router(dispute_management_router)
app.include_router(dispute_notes_router)
app.include_router(disputa_router)
app.include_router(invoice_to_pay_router)
app.include_router(servicios_surveyors_router)

app.include_router(accounting_router)
app.include_router(accounting_adjustments_router)
app.include_router(closing_router)
app.include_router(closing_reports_router)
app.include_router(closing_status_router)
app.include_router(accounting_lines_router)
app.include_router(accounting_auxiliaries_router)
app.include_router(accounting_tax_router)
app.include_router(accounting_workspace_router)
app.include_router(accounting_legal_library_router)
app.include_router(accounting_ai_router)
app.include_router(accounting_financial_statements_router)
app.include_router(accounting_advanced_router)
app.include_router(fixed_assets_router)
app.include_router(gmail_fiscal_router)
app.include_router(monthly_financial_report_router)
app.include_router(tax_scenario_planner_router)
app.include_router(corporate_cards_router)
app.include_router(finance_planning_router)

app.include_router(exchange_rate_router)

app.include_router(password_reset_router)
app.include_router(mobile_auth_router)
app.include_router(user_admin_router)
app.include_router(notifications_router)
app.include_router(som_web_router)
app.include_router(tally_router)
app.include_router(container_web_router)
app.include_router(certificates_web_router)
app.include_router(draft_web_router)
app.include_router(mci_surveys_web_router)
app.include_router(tally_access_router)
from routers.report_links import router as report_links_router
app.include_router(report_links_router)
app.include_router(companies_router)
app.include_router(masterdata_bank_accounts_router)
app.include_router(masterdata_forms_router)

app.include_router(hr.router)
app.include_router(hr_ot_log_router)
app.include_router(payroll_router)
app.include_router(hr_events_router)    
app.include_router(hr_empleados_router)
app.include_router(noticias.router)
app.include_router(hr_policies_router)
app.include_router(hr_salary_calculator_router)
app.include_router(hr_medical_network_router)

app.include_router(reports_ai_router)
app.include_router(container_reports_router)
app.include_router(container_presentation_router)
app.include_router(container_presentation_pdf_router)
app.include_router(proyectos_calculo.router)
app.include_router(vessel_grain_sampling.router)
app.include_router(status_informes.router)
app.include_router(vessel_truck_supervision_router)
app.include_router(draft_survey_router)
app.include_router(draft_survey_extra_router)
app.include_router(draft_survey_filters_router)
app.include_router(draft_survey_unified_router)
app.include_router(draft_survey_headers_router)
app.include_router(draft_survey_word_router)
app.include_router(draft_survey_excel_router)
app.include_router(draft_survey_final_router)
app.include_router(vessel_bunker_reports_router)
app.include_router(vessel_bunker_excel_router)
app.include_router(vessel_bunker_presentation_router)
app.include_router(vessel_bunker_preview_router)
app.include_router(vessel_cargo_condition_router)
app.include_router(crane_router)
app.include_router(crane_reports_router)
app.include_router(vessel_condition_surveys_router)
app.include_router(port_captancy_reports_router)
app.include_router(weight_certificates_router)
app.include_router(
    vessel_holds_inspection_certificates_router
)
app.include_router(sampling_certificates_router)
app.include_router(sealing_certificates_router)
app.include_router(lashing_certificates_router)
app.include_router(logra_reports_router)
app.include_router(logra_web_router)

app.include_router(comercial_router)
app.include_router(comercial_web_router)
app.include_router(comercial_clients_analytics_router)
app.include_router(comercial_ports_analytics_router)
app.include_router(comercial_servicios_analytics_router)
app.include_router(servicios_precios_router)
app.include_router(cotizaciones_router)

app.include_router(dashboard_servicios_router)
app.include_router(dashboard_finanzas_router)
app.include_router(dashboard_comercial_router)
app.include_router(dashboard_informes_router)
app.include_router(portia_router)
app.include_router(service_voice_router)


# ============================================================
# EJECUCIÓN LOCAL
# ============================================================
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)
