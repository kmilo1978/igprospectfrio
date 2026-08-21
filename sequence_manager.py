#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Sequence Manager - Multi-step follow-up campaigns with timing and URL rules

Features:
- Multi-message sequences (up to 10 steps)
- Configurable delays between messages (hours/days)
- URL allowed only after 2nd message (Instagram anti-spam)
- Link shortener integration with per-contact tracking
- Sequence state tracking per contact
- Stop conditions (reply received, unfollow, etc.)
"""

import os
import json
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, asdict, field

import variable_substitution as vs
import link_shortener as ls


# Storage
SEQUENCES_DIR = "sequences"
SEQUENCE_STATE_FILE = "sequence_state.json"


def ensure_sequences_dir():
    """Ensure sequences directory exists"""
    if not os.path.exists(SEQUENCES_DIR):
        os.makedirs(SEQUENCES_DIR)


# ==================== SEQUENCE DEFINITION ====================

@dataclass
class SequenceStep:
    """A single step/message in a sequence"""
    step_number: int
    message_body: str
    delay_hours: float  # Hours to wait after previous step (0 for first)
    allow_url: bool = False  # Whether URLs are allowed in this step
    url: str = ""  # URL to include (if allow_url is True)
    shorten_url: bool = True  # Whether to shorten the URL
    add_tracking: bool = True  # Whether to add UTM params
    stop_if_replied: bool = True  # Stop sequence if contact replied
    step_type: str = "follow_up"  # intro, follow_up, closing, offer


@dataclass 
class Sequence:
    """A complete follow-up sequence"""
    sequence_id: str
    name: str
    description: str
    steps: List[Dict]
    created_at: str
    updated_at: str
    active: bool = True
    url_after_step: int = 2  # Allow URLs only after this step number
    default_url: str = ""  # Default URL for steps that include links
    shorten_urls: bool = True
    variables: List[str] = field(default_factory=list)


# ==================== SEQUENCE CRUD ====================

def create_sequence(name: str, steps: List[Dict], description: str = "",
                    url_after_step: int = 2, default_url: str = "",
                    shorten_urls: bool = True) -> Dict:
    """
    Create a new follow-up sequence
    
    Args:
        name: Sequence name
        steps: List of step definitions
        description: Optional description
        url_after_step: Step number after which URLs are allowed (default: 2)
        default_url: Default URL for link steps
        shorten_urls: Whether to auto-shorten URLs
    
    Returns:
        Sequence dictionary
    
    Example steps:
        [
            {"message_body": "Hola %name%...", "delay_hours": 0},
            {"message_body": "Seguimiento...", "delay_hours": 48},
            {"message_body": "Mira esto: %link%", "delay_hours": 72, "url": "https://..."}
        ]
    """
    ensure_sequences_dir()
    
    sequence_id = f"seq_{int(time.time())}"
    now = datetime.utcnow().isoformat()
    
    # Process steps
    processed_steps = []
    all_variables = []
    
    for i, step_data in enumerate(steps):
        step_num = i + 1
        
        # Determine if URL is allowed in this step
        allow_url = step_num > url_after_step
        
        # If step has URL but it's before allowed step, warn/remove
        step_url = step_data.get('url', '')
        if step_url and not allow_url:
            print(f"[!] Warning: URL in step {step_num} removed (URLs allowed after step {url_after_step})")
            step_url = ''
        
        processed_step = {
            'step_number': step_num,
            'message_body': step_data.get('message_body', ''),
            'delay_hours': step_data.get('delay_hours', 24 if i > 0 else 0),
            'allow_url': allow_url,
            'url': step_url if allow_url else '',
            'shorten_url': step_data.get('shorten_url', shorten_urls),
            'add_tracking': step_data.get('add_tracking', True),
            'stop_if_replied': step_data.get('stop_if_replied', True),
            'step_type': step_data.get('step_type', 'intro' if i == 0 else 'follow_up')
        }
        processed_steps.append(processed_step)
        
        # Detect variables
        vars_in_step = vs.detect_variables(step_data.get('message_body', ''))
        all_variables.extend(vars_in_step)
    
    # Unique variables
    all_variables = list(dict.fromkeys(all_variables))
    
    sequence = {
        'sequence_id': sequence_id,
        'name': name,
        'description': description,
        'steps': processed_steps,
        'created_at': now,
        'updated_at': now,
        'active': True,
        'url_after_step': url_after_step,
        'default_url': default_url,
        'shorten_urls': shorten_urls,
        'variables': all_variables,
        'stats': {
            'contacts_started': 0,
            'contacts_completed': 0,
            'contacts_replied': 0,
            'total_messages_sent': 0
        }
    }
    
    # Validate
    if not name:
        raise ValueError("Sequence name is required")
    if not processed_steps:
        raise ValueError("Sequence must have at least 1 step")
    if len(processed_steps) > 10:
        raise ValueError("Maximum 10 steps per sequence")
    
    # Save
    filepath = os.path.join(SEQUENCES_DIR, f"{sequence_id}.json")
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(sequence, f, indent=2, ensure_ascii=False)
    
    return sequence


def load_sequence(sequence_id: str) -> Optional[Dict]:
    """Load a sequence by ID"""
    filepath = os.path.join(SEQUENCES_DIR, f"{sequence_id}.json")
    if not os.path.exists(filepath):
        return None
    with open(filepath, 'r', encoding='utf-8') as f:
        return json.load(f)


def list_sequences(active_only: bool = False) -> List[Dict]:
    """List all sequences"""
    ensure_sequences_dir()
    sequences = []
    
    for filename in os.listdir(SEQUENCES_DIR):
        if filename.endswith('.json'):
            seq_id = filename.replace('.json', '')
            seq = load_sequence(seq_id)
            if seq:
                if active_only and not seq.get('active', True):
                    continue
                sequences.append(seq)
    
    sequences.sort(key=lambda s: s.get('updated_at', ''), reverse=True)
    return sequences


def update_sequence(sequence_id: str, data: Dict) -> Dict:
    """Update an existing sequence"""
    seq = load_sequence(sequence_id)
    if not seq:
        raise ValueError(f"Sequence {sequence_id} not found")
    
    # Update allowed fields
    for key in ['name', 'description', 'active', 'url_after_step', 
                'default_url', 'shorten_urls']:
        if key in data:
            seq[key] = data[key]
    
    if 'steps' in data:
        # Re-process steps (reuse create logic)
        url_after = seq.get('url_after_step', 2)
        processed_steps = []
        all_variables = []
        
        for i, step_data in enumerate(data['steps']):
            step_num = i + 1
            allow_url = step_num > url_after
            step_url = step_data.get('url', '')
            if step_url and not allow_url:
                step_url = ''
            
            processed_steps.append({
                'step_number': step_num,
                'message_body': step_data.get('message_body', ''),
                'delay_hours': step_data.get('delay_hours', 24 if i > 0 else 0),
                'allow_url': allow_url,
                'url': step_url if allow_url else '',
                'shorten_url': step_data.get('shorten_url', seq.get('shorten_urls', True)),
                'add_tracking': step_data.get('add_tracking', True),
                'stop_if_replied': step_data.get('stop_if_replied', True),
                'step_type': step_data.get('step_type', 'intro' if i == 0 else 'follow_up')
            })
            
            vars_in_step = vs.detect_variables(step_data.get('message_body', ''))
            all_variables.extend(vars_in_step)
        
        seq['steps'] = processed_steps
        seq['variables'] = list(dict.fromkeys(all_variables))
    
    seq['updated_at'] = datetime.utcnow().isoformat()
    
    filepath = os.path.join(SEQUENCES_DIR, f"{sequence_id}.json")
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(seq, f, indent=2, ensure_ascii=False)
    
    return seq


def delete_sequence(sequence_id: str) -> bool:
    """Delete a sequence"""
    filepath = os.path.join(SEQUENCES_DIR, f"{sequence_id}.json")
    if not os.path.exists(filepath):
        return False
    os.remove(filepath)
    return True


# ==================== SEQUENCE STATE TRACKING ====================

def _load_state() -> Dict:
    """Load sequence execution state"""
    if not os.path.exists(SEQUENCE_STATE_FILE):
        return {"contacts": {}}
    try:
        with open(SEQUENCE_STATE_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {"contacts": {}}


def _save_state(state: Dict):
    """Save sequence execution state"""
    try:
        with open(SEQUENCE_STATE_FILE, 'w', encoding='utf-8') as f:
            json.dump(state, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"[!] Error saving sequence state: {e}")


def enroll_contact(sequence_id: str, username: str, contact_data: Dict = None) -> bool:
    """
    Enroll a contact in a sequence
    
    Args:
        sequence_id: Sequence to enroll in
        username: Instagram username of contact
        contact_data: Optional contact data for variable substitution
    
    Returns:
        True if enrolled
    """
    state = _load_state()
    
    # Create contact key
    contact_key = f"{sequence_id}:{username}"
    
    if contact_key in state["contacts"]:
        # Already enrolled
        return False
    
    state["contacts"][contact_key] = {
        "sequence_id": sequence_id,
        "username": username,
        "contact_data": contact_data or {},
        "current_step": 0,  # 0 = not started, 1 = first sent
        "enrolled_at": datetime.utcnow().isoformat(),
        "last_message_at": None,
        "next_message_at": None,
        "status": "active",  # active, completed, replied, stopped
        "messages_sent": []
    }
    
    _save_state(state)
    return True


def get_contact_status(sequence_id: str, username: str) -> Optional[Dict]:
    """Get sequence status for a contact"""
    state = _load_state()
    contact_key = f"{sequence_id}:{username}"
    return state["contacts"].get(contact_key)


def mark_step_sent(sequence_id: str, username: str, step_number: int) -> bool:
    """
    Mark a step as sent for a contact
    
    Args:
        sequence_id: Sequence ID
        username: Contact username
        step_number: Step that was sent
    
    Returns:
        True if updated
    """
    state = _load_state()
    contact_key = f"{sequence_id}:{username}"
    
    if contact_key not in state["contacts"]:
        return False
    
    contact = state["contacts"][contact_key]
    now = datetime.utcnow().isoformat()
    
    contact["current_step"] = step_number
    contact["last_message_at"] = now
    contact["messages_sent"].append({
        "step": step_number,
        "sent_at": now
    })
    
    # Calculate next message time
    seq = load_sequence(sequence_id)
    if seq:
        steps = seq.get("steps", [])
        if step_number < len(steps):
            next_step = steps[step_number]  # 0-indexed, step_number is next
            delay_hours = next_step.get("delay_hours", 24)
            next_time = datetime.utcnow() + timedelta(hours=delay_hours)
            contact["next_message_at"] = next_time.isoformat()
        else:
            # Sequence complete
            contact["status"] = "completed"
            contact["next_message_at"] = None
    
    _save_state(state)
    return True


def mark_contact_replied(sequence_id: str, username: str):
    """Mark a contact as having replied (stops the sequence)"""
    state = _load_state()
    contact_key = f"{sequence_id}:{username}"
    
    if contact_key in state["contacts"]:
        state["contacts"][contact_key]["status"] = "replied"
        state["contacts"][contact_key]["next_message_at"] = None
        _save_state(state)


def stop_contact_sequence(sequence_id: str, username: str, reason: str = "manual"):
    """Stop a sequence for a contact"""
    state = _load_state()
    contact_key = f"{sequence_id}:{username}"
    
    if contact_key in state["contacts"]:
        state["contacts"][contact_key]["status"] = f"stopped:{reason}"
        state["contacts"][contact_key]["next_message_at"] = None
        _save_state(state)


# ==================== SEQUENCE EXECUTION ====================

def get_pending_messages(sequence_id: str = None) -> List[Dict]:
    """
    Get all messages that are due to be sent now
    
    Args:
        sequence_id: Optional filter by sequence
    
    Returns:
        List of pending message dicts with contact info and message content
    """
    state = _load_state()
    now = datetime.utcnow()
    pending = []
    
    for contact_key, contact in state["contacts"].items():
        # Skip non-active contacts
        if contact["status"] != "active":
            continue
        
        # Filter by sequence if specified
        if sequence_id and contact["sequence_id"] != sequence_id:
            continue
        
        # Check if next message is due
        next_at = contact.get("next_message_at")
        if not next_at:
            # First message (step 0 -> 1)
            if contact["current_step"] == 0:
                pending.append(_prepare_pending_message(contact))
            continue
        
        next_time = datetime.fromisoformat(next_at)
        if now >= next_time:
            pending.append(_prepare_pending_message(contact))
    
    return pending


def _prepare_pending_message(contact: Dict) -> Dict:
    """Prepare a pending message with all necessary info"""
    seq = load_sequence(contact["sequence_id"])
    if not seq:
        return None
    
    next_step_num = contact["current_step"]  # 0-indexed for steps list
    steps = seq.get("steps", [])
    
    if next_step_num >= len(steps):
        return None
    
    step = steps[next_step_num]
    
    # Personalize message
    contact_data = contact.get("contact_data", {})
    variable_mapping = vs.create_auto_mapping(
        vs.detect_variables(step["message_body"]),
        list(contact_data.keys())
    )
    
    # Handle URL in message
    link_url = step.get("url") or seq.get("default_url", "")
    message_body = step["message_body"]
    
    if link_url and step.get("allow_url", False):
        # Prepare the link
        final_link = ls.prepare_link_for_message(
            link_url,
            campaign_name=seq.get("name", ""),
            contact_username=contact["username"],
            shorten=step.get("shorten_url", True),
            add_tracking=step.get("add_tracking", True)
        )
        # Add link to contact_data for %link% substitution
        contact_data["__LINK_PLACEHOLDER__"] = final_link
        variable_mapping["link"] = "__LINK_PLACEHOLDER__"
    elif "%link%" in message_body and not step.get("allow_url", False):
        # Remove %link% placeholder if URLs not allowed in this step
        message_body = message_body.replace("%link%", "")
    
    # Personalize
    personalized = vs.substitute_variables(message_body, contact_data, variable_mapping)
    
    return {
        "sequence_id": contact["sequence_id"],
        "sequence_name": seq.get("name", ""),
        "username": contact["username"],
        "step_number": next_step_num + 1,  # 1-indexed for display
        "total_steps": len(steps),
        "message": personalized,
        "step_type": step.get("step_type", "follow_up"),
        "has_url": bool(link_url and step.get("allow_url")),
        "contact_data": contact_data
    }


def get_sequence_progress(sequence_id: str) -> Dict:
    """
    Get overall progress for a sequence
    
    Returns:
        Dict with enrollment counts, step distribution, completion rate
    """
    state = _load_state()
    seq = load_sequence(sequence_id)
    
    if not seq:
        return {"error": "Sequence not found"}
    
    total = 0
    active = 0
    completed = 0
    replied = 0
    stopped = 0
    step_distribution = {}
    
    for contact_key, contact in state["contacts"].items():
        if contact["sequence_id"] != sequence_id:
            continue
        
        total += 1
        status = contact["status"]
        
        if status == "active":
            active += 1
        elif status == "completed":
            completed += 1
        elif status == "replied":
            replied += 1
        elif status.startswith("stopped"):
            stopped += 1
        
        step = contact["current_step"]
        step_distribution[step] = step_distribution.get(step, 0) + 1
    
    return {
        "sequence_id": sequence_id,
        "name": seq.get("name"),
        "total_steps": len(seq.get("steps", [])),
        "total_enrolled": total,
        "active": active,
        "completed": completed,
        "replied": replied,
        "stopped": stopped,
        "completion_rate": round((completed / total * 100), 1) if total > 0 else 0,
        "reply_rate": round((replied / total * 100), 1) if total > 0 else 0,
        "step_distribution": step_distribution
    }


# ==================== TEMPLATES ====================

def get_sequence_templates() -> List[Dict]:
    """
    Get pre-built sequence templates
    
    Returns:
        List of template sequences ready to use
    """
    return [
        {
            "name": "Prospección B2B (3 pasos)",
            "description": "Secuencia de 3 mensajes para prospectar empresas. Link en mensaje 3.",
            "url_after_step": 2,
            "steps": [
                {
                    "message_body": "%greeting% %name% %emoji%\n\n{Vi tu perfil|Me llamó la atención tu trabajo|Estuve viendo lo que hacen en %company%} y {me pareció muy interesante|me gustó mucho|me impresionó}.\n\n{Trabajo en|Soy de} una empresa que ayuda a negocios como el tuyo a %benefit%.\n\n{¿Te gustaría saber más?|¿Te interesa que te cuente?|¿Podemos hablar al respecto?}\n\n%closing%",
                    "delay_hours": 0,
                    "step_type": "intro"
                },
                {
                    "message_body": "%greeting% %name%\n\n{Te escribí hace unos días|Quería hacer seguimiento a mi mensaje anterior}. {Entiendo que estás ocupado/a|Sé que tienes mucho trabajo}.\n\n{Te cuento rápido|En resumen}: {hemos ayudado a empresas similares|trabajamos con negocios como el tuyo} a {conseguir resultados increíbles|crecer significativamente}.\n\n{¿Tienes 5 minutos esta semana?|¿Te parece si coordinamos una llamada corta?}\n\n%closing%",
                    "delay_hours": 48,
                    "step_type": "follow_up"
                },
                {
                    "message_body": "%name%, {último mensaje|no quiero ser insistente} %emoji%\n\n{Te dejo aquí|Mira este} {un caso de éxito|ejemplo de lo que hacemos}: %link%\n\n{Si te interesa, me avisas|Cuando quieras lo revisamos|Sin presión, ahí queda por si te interesa}.\n\n{Éxitos con todo!|Te deseo lo mejor!|Mucho éxito!} %emoji%",
                    "delay_hours": 72,
                    "step_type": "offer",
                    "url": ""
                }
            ]
        },
        {
            "name": "Colaboración Influencer (4 pasos)",
            "description": "Secuencia para proponer colaboración a influencers/creadores.",
            "url_after_step": 2,
            "steps": [
                {
                    "message_body": "%greeting% %name% %emoji%\n\n{Soy fan de tu contenido|Me encanta lo que haces|Tu contenido es genial}. {Especialmente|Sobre todo} {tus posts sobre|lo que compartiste de} %topic%.\n\n{Represento a|Trabajo con} %brand% y {creo que haríamos un match perfecto|me encantaría explorar una colaboración}.\n\n{¿Te interesa?|¿Qué opinas?}",
                    "delay_hours": 0,
                    "step_type": "intro"
                },
                {
                    "message_body": "%name% {quería|quiero} hacer seguimiento %emoji%\n\n{La propuesta es simple|Te cuento la idea}: {tú creas contenido como siempre|mantienes tu estilo} y nosotros {te compensamos|te patrocinamos|cubrimos los costos}.\n\n{Otros creadores como tú|Gente de tu nivel} {ya trabajan con nosotros|lo han hecho y les fue genial}.\n\n{¿Hablamos?|¿Te gustaría saber los detalles?}",
                    "delay_hours": 48,
                    "step_type": "follow_up"
                },
                {
                    "message_body": "%greeting% %name%\n\n{Te comparto|Aquí te dejo} {más info|los detalles de la propuesta}: %link%\n\n{Incluye|Ahí verás}: compensación, timeline y {lo que necesitamos|expectativas}.\n\n{Sin compromiso|Revísalo cuando puedas} %emoji%",
                    "delay_hours": 72,
                    "step_type": "offer",
                    "url": ""
                },
                {
                    "message_body": "%name%, {entiendo si no es buen momento|respeto tu tiempo} %emoji%\n\n{Solo quería|Último mensaje}: la oferta sigue en pie {si cambias de opinión|cuando quieras}.\n\n{Te deseo mucho éxito|Sigue creando contenido genial|Mucho éxito con todo}! 🙌",
                    "delay_hours": 120,
                    "step_type": "closing"
                }
            ]
        },
        {
            "name": "Venta de Servicio (3 pasos)",
            "description": "Secuencia corta para vender un servicio. Link con acortador en paso 3.",
            "url_after_step": 2,
            "steps": [
                {
                    "message_body": "%time_greeting% %name% %emoji%\n\n{Noté que|Vi que|Me di cuenta de que} {podrías necesitar|te beneficiaría} %service%.\n\n{Trabajo en esto hace años|Tengo experiencia ayudando a gente como tú} y {los resultados hablan solos|he tenido muy buenos resultados}.\n\n{¿Te cuento más?|¿Quieres que te explique?|¿Tienes un minuto?}",
                    "delay_hours": 0,
                    "step_type": "intro"
                },
                {
                    "message_body": "%greeting% %name%\n\n{Seguimiento rápido|Te escribo de nuevo} %emoji%\n\n{Un dato|Para que sepas}: {el 80% de mis clientes|la mayoría de la gente que trabaja conmigo} {ve resultados en la primera semana|nota la diferencia rápido}.\n\n{¿Te interesa probarlo?|¿Quieres ver cómo funciona?}",
                    "delay_hours": 48,
                    "step_type": "follow_up"
                },
                {
                    "message_body": "%name% {te dejo|aquí va} {el link con toda la info|mi página con detalles}: %link%\n\n{Tiene|Incluye} {precios, testimonios y FAQ|todo lo que necesitas saber}.\n\n{Cualquier duda me escribes|Estoy para ayudarte|Me avisas si tienes preguntas} %emoji%\n\n%closing%",
                    "delay_hours": 72,
                    "step_type": "offer",
                    "url": ""
                }
            ]
        }
    ]


if __name__ == "__main__":
    print("Sequence Manager Demo")
    print("=" * 60)
    
    # Show templates
    templates = get_sequence_templates()
    print(f"\nAvailable templates: {len(templates)}")
    for t in templates:
        print(f"  - {t['name']} ({len(t['steps'])} steps)")
    
    # Create a test sequence from template
    template = templates[0]
    print(f"\nCreating sequence from template: {template['name']}")
    
    seq = create_sequence(
        name=template['name'],
        steps=template['steps'],
        description=template['description'],
        url_after_step=template['url_after_step'],
        default_url="https://example.com/offer",
        shorten_urls=True
    )
    
    print(f"  ID: {seq['sequence_id']}")
    print(f"  Steps: {len(seq['steps'])}")
    print(f"  Variables: {seq['variables']}")
    print(f"  URL allowed after step: {seq['url_after_step']}")
    
    # Enroll a test contact
    print(f"\nEnrolling test contact...")
    enroll_contact(seq['sequence_id'], "test_user", {
        "name": "Carlos",
        "company": "TechCo",
        "benefit": "aumentar sus ventas un 50%"
    })
    
    # Get pending messages
    pending = get_pending_messages(seq['sequence_id'])
    print(f"\nPending messages: {len(pending)}")
    if pending:
        msg = pending[0]
        print(f"  To: @{msg['username']}")
        print(f"  Step: {msg['step_number']}/{msg['total_steps']}")
        print(f"  Message:\n    {msg['message'][:150]}...")
    
    # Cleanup
    delete_sequence(seq['sequence_id'])
    # Clean state
    if os.path.exists(SEQUENCE_STATE_FILE):
        os.remove(SEQUENCE_STATE_FILE)
    print("\nDemo cleanup done.")
