from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.config import settings

templates = Jinja2Templates(directory=str(settings.base_dir / "app" / "templates"))
ui_router = APIRouter(tags=["ui"])


def _render(request: Request, template_name: str, **context) -> HTMLResponse:
    page_context = {
        "request": request,
        "app_name": settings.app_name,
        **context,
    }
    return templates.TemplateResponse(
        request=request,
        name=template_name,
        context=page_context,
    )


@ui_router.get("/ui", response_class=HTMLResponse, name="ui_home")
def ui_home(request: Request) -> HTMLResponse:
    """Render the overview page."""
    return _render(
        request,
        "index.html",
        page_id="overview",
        page_title="系统概览",
        page_description="展示当前系统状态、实验数据概况与常用操作入口。",
    )


@ui_router.get("/ui/emails", response_class=HTMLResponse, name="ui_emails")
def ui_emails(request: Request) -> HTMLResponse:
    """Render the email list page."""
    return _render(
        request,
        "emails.html",
        page_id="emails",
        page_title="邮件列表",
        page_description="查看已导入邮件，并触发 IMAP 导入、单封分类和批量分类。",
    )


@ui_router.get("/ui/emails/{email_id}", response_class=HTMLResponse, name="ui_email_detail")
def ui_email_detail(request: Request, email_id: int) -> HTMLResponse:
    """Render the email detail page."""
    return _render(
        request,
        "email_detail.html",
        page_id="email-detail",
        email_id=email_id,
        page_title=f"邮件详情 #{email_id}",
        page_description="查看单封邮件的分类结果、规则命中、日志链路与人工修正入口。",
    )


@ui_router.get("/ui/classifications", response_class=HTMLResponse, name="ui_classifications")
def ui_classifications(request: Request) -> HTMLResponse:
    """Render the classification result page."""
    return _render(
        request,
        "classifications.html",
        page_id="classifications",
        page_title="分类结果",
        page_description="查看分类概览、分类来源、置信度、理由和邮件跳转入口。",
    )


@ui_router.get("/ui/rules", response_class=HTMLResponse, name="ui_rules")
def ui_rules(request: Request) -> HTMLResponse:
    """Render the rule management list page."""
    return _render(
        request,
        "rules.html",
        page_id="rules",
        page_title="规则管理",
        page_description="查看现有规则，并对规则执行编辑和启停操作。",
    )


@ui_router.get("/ui/rules/new", response_class=HTMLResponse, name="ui_rule_create")
def ui_rule_create(request: Request) -> HTMLResponse:
    """Render the rule creation and draft assistant page."""
    return _render(
        request,
        "rule_create.html",
        page_id="rule-create",
        page_title="新建规则",
        page_description="填写规则表单，或通过规则草稿助手生成候选规则后回填审核。",
    )
