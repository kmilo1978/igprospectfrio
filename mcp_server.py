#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Instagram Outreach MCP Server

Model Context Protocol server that exposes the Instagram outreach tool
functionality as MCP tools. Allows AI assistants to manage campaigns,
sequences, account pools, and send messages programmatically.
"""

import sys
import json
import asyncio
from typing import Any

# MCP SDK
try:
    from mcp.server import Server
    from mcp.server.stdio import stdio_server
    from mcp.types import Tool, TextContent
except ImportError:
    print("Error: MCP SDK not installed. Run: pip install mcp", file=sys.stderr)
    sys.exit(1)

# Local modules
import account_tiers as at
import account_pool as ap
import warmup_scheduler as ws
import sequence_manager as sm
import link_shortener as ls
import variable_substitution as vs
import campaign_manager as cm


# ==================== MCP SERVER ====================

server = Server("instagram-outreach")


@server.list_tools()
async def list_tools() -> list[Tool]:
    """List all available tools"""
    return [
        # Account Tiers
        Tool(
            name="get_account_tiers",
            description="Get all account tier configurations with rate limits based on account age (nueva, crecimiento, establecida, muy_establecida)",
            inputSchema={"type": "object", "properties": {}, "required": []}
        ),
        Tool(
            name="get_tier_defaults",
            description="Get default rate limits for a specific account tier",
            inputSchema={
                "type": "object",
                "properties": {
                    "tier_id": {
                        "type": "string",
                        "enum": ["nueva", "crecimiento", "establecida", "muy_establecida"],
                        "description": "Account tier ID"
                    }
                },
                "required": ["tier_id"]
            }
        ),

        # Account Pool
        Tool(
            name="pool_add_account",
            description="Add an Instagram account to the rotation pool",
            inputSchema={
                "type": "object",
                "properties": {
                    "username": {"type": "string", "description": "Instagram username"},
                    "password": {"type": "string", "description": "Instagram password"},
                    "account_tier": {
                        "type": "string",
                        "enum": ["nueva", "crecimiento", "establecida", "muy_establecida"],
                        "description": "Account tier based on age"
                    },
                    "notes": {"type": "string", "description": "Optional notes about this account"}
                },
                "required": ["username", "password", "account_tier"]
            }
        ),
        Tool(
            name="pool_remove_account",
            description="Remove an account from the rotation pool",
            inputSchema={
                "type": "object",
                "properties": {
                    "username": {"type": "string", "description": "Instagram username to remove"}
                },
                "required": ["username"]
            }
        ),
        Tool(
            name="pool_status",
            description="Get complete status of the account pool (available accounts, capacity, cooldowns)",
            inputSchema={"type": "object", "properties": {}, "required": []}
        ),
        Tool(
            name="pool_set_cooldown",
            description="Put an account in cooldown (e.g., after rate limit)",
            inputSchema={
                "type": "object",
                "properties": {
                    "username": {"type": "string", "description": "Instagram username"},
                    "hours": {"type": "number", "description": "Hours of cooldown (default: 1)"},
                    "reason": {"type": "string", "description": "Reason for cooldown"}
                },
                "required": ["username"]
            }
        ),

        # Warmup
        Tool(
            name="warmup_start",
            description="Start a warmup schedule for a new/inactive account. Gradually increases rate limits over days.",
            inputSchema={
                "type": "object",
                "properties": {
                    "username": {"type": "string", "description": "Instagram username"},
                    "account_tier": {
                        "type": "string",
                        "enum": ["nueva", "crecimiento", "establecida", "muy_establecida"],
                        "description": "Account tier"
                    }
                },
                "required": ["username", "account_tier"]
            }
        ),
        Tool(
            name="warmup_status",
            description="Get warmup progress for an account",
            inputSchema={
                "type": "object",
                "properties": {
                    "username": {"type": "string", "description": "Instagram username"}
                },
                "required": ["username"]
            }
        ),

        # Sequences
        Tool(
            name="sequence_create",
            description="Create a multi-step follow-up sequence. URLs only allowed after step 2. Use spin syntax {opt1|opt2} and variables %name% for personalization.",
            inputSchema={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Sequence name"},
                    "description": {"type": "string", "description": "Sequence description"},
                    "url_after_step": {"type": "integer", "description": "Step number after which URLs are allowed (default: 2)"},
                    "default_url": {"type": "string", "description": "Default URL to use in link steps"},
                    "shorten_urls": {"type": "boolean", "description": "Auto-shorten URLs (default: true)"},
                    "steps": {
                        "type": "array",
                        "description": "Array of sequence steps",
                        "items": {
                            "type": "object",
                            "properties": {
                                "message_body": {"type": "string", "description": "Message template with variables and spin syntax"},
                                "delay_hours": {"type": "number", "description": "Hours to wait after previous step (0 for first)"},
                                "step_type": {"type": "string", "enum": ["intro", "follow_up", "offer", "closing"]},
                                "url": {"type": "string", "description": "URL for this step (only works after url_after_step)"}
                            },
                            "required": ["message_body", "delay_hours"]
                        }
                    }
                },
                "required": ["name", "steps"]
            }
        ),
        Tool(
            name="sequence_list",
            description="List all follow-up sequences",
            inputSchema={
                "type": "object",
                "properties": {
                    "active_only": {"type": "boolean", "description": "Only show active sequences"}
                },
                "required": []
            }
        ),
        Tool(
            name="sequence_get_templates",
            description="Get pre-built sequence templates (B2B, Influencer, Service Sales)",
            inputSchema={"type": "object", "properties": {}, "required": []}
        ),
        Tool(
            name="sequence_enroll",
            description="Enroll a contact in a follow-up sequence",
            inputSchema={
                "type": "object",
                "properties": {
                    "sequence_id": {"type": "string", "description": "Sequence ID"},
                    "username": {"type": "string", "description": "Instagram username of the contact"},
                    "contact_data": {
                        "type": "object",
                        "description": "Contact data for variable substitution (name, company, etc.)"
                    }
                },
                "required": ["sequence_id", "username"]
            }
        ),
        Tool(
            name="sequence_progress",
            description="Get execution progress for a sequence (enrolled, active, completed, replied)",
            inputSchema={
                "type": "object",
                "properties": {
                    "sequence_id": {"type": "string", "description": "Sequence ID"}
                },
                "required": ["sequence_id"]
            }
        ),
        Tool(
            name="sequence_pending",
            description="Get all messages due to be sent now for a sequence",
            inputSchema={
                "type": "object",
                "properties": {
                    "sequence_id": {"type": "string", "description": "Sequence ID (optional, all if empty)"}
                },
                "required": []
            }
        ),

        # Link Shortener
        Tool(
            name="shorten_link",
            description="Shorten a URL with optional UTM tracking params. Supports TinyURL (free), Bitly, custom domain.",
            inputSchema={
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "URL to shorten"},
                    "campaign_name": {"type": "string", "description": "Campaign name for UTM tracking"},
                    "contact_username": {"type": "string", "description": "Contact username for per-user tracking"},
                    "shorten": {"type": "boolean", "description": "Whether to shorten (default: true)"},
                    "add_tracking": {"type": "boolean", "description": "Whether to add UTM params (default: true)"}
                },
                "required": ["url"]
            }
        ),

        # Personalization
        Tool(
            name="personalize_message",
            description="Preview a personalized message with variables, spin syntax, and optional link. Shows 3 variations.",
            inputSchema={
                "type": "object",
                "properties": {
                    "message": {"type": "string", "description": "Message template with %variables% and {spin|syntax}"},
                    "contact_data": {
                        "type": "object",
                        "description": "Contact data (name, company, etc.)"
                    },
                    "link_url": {"type": "string", "description": "Optional URL to insert at %link%"}
                },
                "required": ["message"]
            }
        ),
        Tool(
            name="message_antispam_score",
            description="Calculate anti-spam uniqueness score (0-100) for a message template. Higher = less likely to be flagged.",
            inputSchema={
                "type": "object",
                "properties": {
                    "message": {"type": "string", "description": "Message template to score"}
                },
                "required": ["message"]
            }
        ),
        Tool(
            name="get_builtin_variables",
            description="Get list of all available built-in variables (%greeting%, %emoji%, %day%, etc.) with descriptions",
            inputSchema={"type": "object", "properties": {}, "required": []}
        ),

        # Campaigns
        Tool(
            name="campaign_create",
            description="Create a campaign (legacy system - for simple multi-message campaigns)",
            inputSchema={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Campaign name"},
                    "description": {"type": "string", "description": "Campaign description"},
                    "messages": {
                        "type": "array",
                        "description": "Array of message objects with body and delay",
                        "items": {
                            "type": "object",
                            "properties": {
                                "body": {"type": "string", "description": "Message body"},
                                "delay_after_previous": {"type": "number", "description": "Hours to wait"}
                            },
                            "required": ["body"]
                        }
                    }
                },
                "required": ["name", "messages"]
            }
        ),
        Tool(
            name="campaign_list",
            description="List all campaigns",
            inputSchema={
                "type": "object",
                "properties": {
                    "active_only": {"type": "boolean", "description": "Only active campaigns"}
                },
                "required": []
            }
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict[str, Any]) -> list[TextContent]:
    """Handle tool calls"""
    try:
        result = _execute_tool(name, arguments)
        return [TextContent(type="text", text=json.dumps(result, ensure_ascii=False, indent=2))]
    except Exception as e:
        return [TextContent(type="text", text=json.dumps({"error": str(e)}, ensure_ascii=False))]


def _execute_tool(name: str, args: dict) -> Any:
    """Execute a tool and return result"""

    # ===== ACCOUNT TIERS =====
    if name == "get_account_tiers":
        tiers = {}
        for tier_id in at.get_all_tiers():
            tiers[tier_id] = at.get_tier_for_display(tier_id)
        return {"tiers": tiers}

    elif name == "get_tier_defaults":
        return at.get_tier_defaults(args["tier_id"])

    # ===== ACCOUNT POOL =====
    elif name == "pool_add_account":
        success = ap.add_account(
            args["username"], args["password"],
            args["account_tier"], args.get("notes", "")
        )
        return {"success": success, "message": f"Account {args['username']} {'added' if success else 'already exists'}"}

    elif name == "pool_remove_account":
        success = ap.remove_account(args["username"])
        return {"success": success}

    elif name == "pool_status":
        status = ap.get_pool_status()
        status["capacity"] = ap.get_pool_capacity()
        return status

    elif name == "pool_set_cooldown":
        ap.set_cooldown(args["username"], args.get("hours", 1.0), args.get("reason", ""))
        return {"success": True, "message": f"{args['username']} in cooldown for {args.get('hours', 1)}h"}

    # ===== WARMUP =====
    elif name == "warmup_start":
        progress = ws.start_warmup(args["username"], args["account_tier"])
        return {
            "success": True,
            "username": progress.username,
            "total_days": progress.total_days,
            "end_date": progress.warmup_end_date,
            "initial_limits": {
                "dm_per_hour": progress.current_dm_per_hour,
                "dm_per_day": progress.current_dm_per_day
            }
        }

    elif name == "warmup_status":
        display = ws.get_warmup_schedule_display(args["username"])
        return display

    # ===== SEQUENCES =====
    elif name == "sequence_create":
        seq = sm.create_sequence(
            name=args["name"],
            steps=args["steps"],
            description=args.get("description", ""),
            url_after_step=args.get("url_after_step", 2),
            default_url=args.get("default_url", ""),
            shorten_urls=args.get("shorten_urls", True)
        )
        return {"success": True, "sequence": seq}

    elif name == "sequence_list":
        sequences = sm.list_sequences(active_only=args.get("active_only", False))
        return {"sequences": sequences, "count": len(sequences)}

    elif name == "sequence_get_templates":
        return {"templates": sm.get_sequence_templates()}

    elif name == "sequence_enroll":
        enrolled = sm.enroll_contact(
            args["sequence_id"], args["username"],
            args.get("contact_data", {})
        )
        return {"success": enrolled, "message": "Enrolled" if enrolled else "Already enrolled"}

    elif name == "sequence_progress":
        return sm.get_sequence_progress(args["sequence_id"])

    elif name == "sequence_pending":
        seq_id = args.get("sequence_id")
        pending = sm.get_pending_messages(seq_id)
        return {"pending": pending, "count": len(pending)}

    # ===== LINK SHORTENER =====
    elif name == "shorten_link":
        final = ls.prepare_link_for_message(
            args["url"],
            campaign_name=args.get("campaign_name", ""),
            contact_username=args.get("contact_username", ""),
            shorten=args.get("shorten", True),
            add_tracking=args.get("add_tracking", True)
        )
        return {"original": args["url"], "shortened": final}

    # ===== PERSONALIZATION =====
    elif name == "personalize_message":
        message = args["message"]
        contact_data = args.get("contact_data", {"name": "Juan", "company": "TechCo"})
        link_url = args.get("link_url")
        
        variables = vs.detect_variables(message)
        mapping = {v: v for v in variables if v in contact_data}
        
        variations = []
        for _ in range(3):
            personalized = vs.personalize_message(message, contact_data, mapping, link_url=link_url)
            variations.append(personalized)
        
        return {
            "variations": variations,
            "variables_detected": variables,
            "spin_groups": len(vs.detect_spin_groups(message))
        }

    elif name == "message_antispam_score":
        return vs.get_message_uniqueness_score(args["message"])

    elif name == "get_builtin_variables":
        return {"variables": vs.get_available_variables_info()}

    # ===== CAMPAIGNS =====
    elif name == "campaign_create":
        campaign = cm.create_campaign(
            name=args["name"],
            messages=args["messages"],
            description=args.get("description", "")
        )
        return {"success": True, "campaign": campaign}

    elif name == "campaign_list":
        campaigns = cm.list_campaigns(active_only=args.get("active_only", False))
        return {"campaigns": campaigns, "count": len(campaigns)}

    else:
        return {"error": f"Unknown tool: {name}"}


# ==================== MAIN ====================

async def main():
    """Run the MCP server via stdio"""
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
