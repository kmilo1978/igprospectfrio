#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Variable Substitution & Spin Syntax for Anti-Spam Message Personalization

Supports:
- %variable% - CSV column variables
- {option1|option2|option3} - Spin syntax (random selection per message)
- Built-in variables: %date%, %day%, %time%, %greeting%, %random_emoji%, etc.
"""

import re
import random
from datetime import datetime
from typing import Dict, List, Optional, Tuple
import pandas as pd


# ==================== BUILT-IN VARIABLES ====================

GREETINGS = [
    "Hola", "Hey", "Buenas", "Qué tal", "Saludos", "Hola!"
]

GREETINGS_FORMAL = [
    "Estimado/a", "Buen día", "Cordial saludo", "Saludos cordiales"
]

CLOSINGS = [
    "Saludos", "Un abrazo", "Quedo atento", "Hablamos pronto",
    "Te mando un saludo", "Éxitos"
]

EMOJIS_FRIENDLY = ["👋", "🙌", "✨", "🚀", "💪", "🔥", "⭐", "💡", "🎯", "👏"]
EMOJIS_PROFESSIONAL = ["📈", "💼", "🤝", "📊", "✅", "📌", "🎯", "💡"]

CONNECTORS = [
    "Por cierto", "Además", "A propósito", "Te cuento que",
    "Quería comentarte que", "Me gustaría que"
]

INTROS_CASUAL = [
    "Vi tu perfil y me pareció muy interesante",
    "Me llamó la atención tu contenido",
    "Estuve viendo tu trabajo y me encantó",
    "Tu perfil me pareció genial"
]

INTROS_PROFESSIONAL = [
    "He estado siguiendo su trabajo y me parece excelente",
    "Su perfil profesional me resultó muy relevante",
    "Me impresionó la calidad de su contenido"
]


def get_builtin_variables() -> Dict[str, str]:
    """
    Get current values for all built-in variables
    
    Returns:
        Dictionary of variable_name -> current_value
    """
    now = datetime.now()
    hour = now.hour
    
    # Time-based greeting
    if hour < 12:
        time_greeting = "Buenos días"
    elif hour < 18:
        time_greeting = "Buenas tardes"
    else:
        time_greeting = "Buenas noches"
    
    # Day name in Spanish
    days_es = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
    months_es = ["enero", "febrero", "marzo", "abril", "mayo", "junio",
                 "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
    
    return {
        # Date/Time
        "date": now.strftime("%d/%m/%Y"),
        "day": days_es[now.weekday()],
        "month": months_es[now.month - 1],
        "year": str(now.year),
        "time": now.strftime("%H:%M"),
        "time_greeting": time_greeting,
        
        # Random elements (changes per message for anti-spam)
        "greeting": random.choice(GREETINGS),
        "greeting_formal": random.choice(GREETINGS_FORMAL),
        "closing": random.choice(CLOSINGS),
        "emoji": random.choice(EMOJIS_FRIENDLY),
        "emoji_pro": random.choice(EMOJIS_PROFESSIONAL),
        "connector": random.choice(CONNECTORS),
        "intro_casual": random.choice(INTROS_CASUAL),
        "intro_professional": random.choice(INTROS_PROFESSIONAL),
        
        # Utilities
        "br": "\n",
        "space": " "
    }


def get_available_variables_info() -> List[Dict]:
    """
    Get list of all available built-in variables with descriptions
    
    Returns:
        List of dicts with name, description, example
    """
    return [
        {"name": "date", "description": "Fecha actual (DD/MM/YYYY)", "example": "21/08/2026"},
        {"name": "day", "description": "Día de la semana", "example": "Viernes"},
        {"name": "month", "description": "Mes actual", "example": "agosto"},
        {"name": "year", "description": "Año actual", "example": "2026"},
        {"name": "time", "description": "Hora actual (HH:MM)", "example": "14:30"},
        {"name": "time_greeting", "description": "Saludo según hora del día", "example": "Buenas tardes"},
        {"name": "greeting", "description": "Saludo casual aleatorio", "example": "Hola / Hey / Qué tal"},
        {"name": "greeting_formal", "description": "Saludo formal aleatorio", "example": "Buen día / Estimado"},
        {"name": "closing", "description": "Despedida aleatoria", "example": "Saludos / Un abrazo"},
        {"name": "emoji", "description": "Emoji amigable aleatorio", "example": "👋 / 🚀 / ✨"},
        {"name": "emoji_pro", "description": "Emoji profesional aleatorio", "example": "📈 / 🤝 / 💼"},
        {"name": "connector", "description": "Conector aleatorio para unir ideas", "example": "Por cierto / Además"},
        {"name": "intro_casual", "description": "Intro casual aleatoria", "example": "Vi tu perfil y..."},
        {"name": "intro_professional", "description": "Intro profesional aleatoria", "example": "He estado siguiendo su trabajo..."},
        {"name": "br", "description": "Salto de línea", "example": "\\n"},
        {"name": "space", "description": "Espacio extra", "example": " "},
    ]


# ==================== SPIN SYNTAX ====================

def process_spin_syntax(text: str) -> str:
    """
    Process spin syntax: {option1|option2|option3} -> picks one randomly
    
    Supports nested spins: {Hello|Hi {there|friend}}
    
    Args:
        text: Message with spin syntax
    
    Returns:
        Message with one random option selected per spin group
    
    Example:
        "{Hola|Hey|Qué tal} %name%, {vi tu perfil|me gustó tu contenido}"
        -> "Hey Juan, me gustó tu contenido"
    """
    # Process from innermost to outermost (handle nesting)
    max_iterations = 10  # Prevent infinite loops
    iteration = 0
    
    while '{' in text and '|' in text and iteration < max_iterations:
        iteration += 1
        # Find innermost spin group (no nested braces inside)
        pattern = r'\{([^{}]+)\}'
        
        def replace_spin(match):
            options = match.group(1).split('|')
            return random.choice(options).strip()
        
        new_text = re.sub(pattern, replace_spin, text)
        if new_text == text:
            break  # No more replacements possible
        text = new_text
    
    return text


def detect_spin_groups(text: str) -> List[Dict]:
    """
    Detect all spin groups in text for preview/editing
    
    Args:
        text: Message with spin syntax
    
    Returns:
        List of dicts with 'full_match', 'options', 'position'
    """
    pattern = r'\{([^{}]+)\}'
    groups = []
    
    for match in re.finditer(pattern, text):
        options = match.group(1).split('|')
        groups.append({
            'full_match': match.group(0),
            'options': [opt.strip() for opt in options],
            'position': match.start(),
            'num_options': len(options)
        })
    
    return groups


# ==================== MAIN SUBSTITUTION ENGINE ====================

def detect_variables(text: str) -> List[str]:
    """
    Detect variables in message text using %Variable% pattern
    
    Args:
        text: Message text with variables
    
    Returns:
        List of unique variable names (without % symbols)
    """
    pattern = r'%([a-zA-Z0-9_]+)%'
    variables = re.findall(pattern, text)
    return list(dict.fromkeys(variables))


def substitute_variables(message: str, contact_data: Dict, variable_mapping: Dict[str, str]) -> str:
    """
    Replace %Variable% placeholders with actual values from contact data
    
    Args:
        message: Message template with %Variable% placeholders
        contact_data: Dictionary containing contact data (row from DataFrame)
        variable_mapping: Mapping of variable names to CSV column names
    
    Returns:
        Message with variables replaced
    """
    result = message
    
    # First: process built-in variables
    builtins = get_builtin_variables()
    for var_name, var_value in builtins.items():
        placeholder = f'%{var_name}%'
        if placeholder in result:
            result = result.replace(placeholder, var_value)
    
    # Second: replace CSV-mapped variables
    for variable, csv_column in variable_mapping.items():
        placeholder = f'%{variable}%'
        
        if csv_column not in contact_data:
            result = result.replace(placeholder, '')
            continue
        
        value = str(contact_data[csv_column]).strip()
        
        if value and value.lower() not in ['nan', 'none', '']:
            result = result.replace(placeholder, value)
        else:
            result = result.replace(placeholder, '')
    
    # Third: process spin syntax AFTER variable substitution
    result = process_spin_syntax(result)
    
    # Clean up extra spaces
    result = re.sub(r' +', ' ', result)
    result = result.strip()
    
    return result


def personalize_message(message: str, contact_data: Dict = None, 
                        variable_mapping: Dict[str, str] = None,
                        link_url: str = None, 
                        shorten_link: bool = False) -> str:
    """
    Full message personalization pipeline:
    1. Substitute built-in variables
    2. Substitute CSV variables  
    3. Process spin syntax
    4. Insert/shorten links if provided
    
    Args:
        message: Raw message template
        contact_data: Contact row data (optional)
        variable_mapping: Variable to column mapping (optional)
        link_url: URL to insert where %link% appears (optional)
        shorten_link: Whether to shorten the URL (optional)
    
    Returns:
        Fully personalized message
    """
    if contact_data is None:
        contact_data = {}
    if variable_mapping is None:
        variable_mapping = {}
    
    # Handle link placeholder
    if link_url:
        if shorten_link:
            try:
                import link_shortener
                shortened = link_shortener.shorten_url(link_url)
                if shortened:
                    link_url = shortened
            except ImportError:
                pass  # Use original URL if shortener not available
        
        variable_mapping['link'] = '__LINK_PLACEHOLDER__'
        contact_data['__LINK_PLACEHOLDER__'] = link_url
    
    return substitute_variables(message, contact_data, variable_mapping)


# ==================== AUTO-MAPPING ====================

def create_auto_mapping(variables: List[str], df_columns: List[str]) -> Dict[str, str]:
    """
    Automatically create variable mapping by matching variable names to column names
    """
    mapping = {}
    builtins = get_builtin_variables()
    column_lookup = {col.lower(): col for col in df_columns}

    for variable in variables:
        var_lower = variable.lower()
        
        # Skip built-in variables
        if var_lower in builtins:
            continue
        
        # Skip special variables
        if var_lower in ['link', 'url']:
            continue
        
        # Try exact match
        if var_lower in column_lookup:
            mapping[variable] = column_lookup[var_lower]
            continue
        
        # Try partial match
        for col_lower, col_original in column_lookup.items():
            if var_lower in col_lower or col_lower in var_lower:
                mapping[variable] = col_original
                break

    return mapping


def validate_mapping(variables: List[str], df_columns: List[str],
                     variable_mapping: Dict[str, str]) -> Tuple[bool, List[str]]:
    """Validate that all variables can be mapped to DataFrame columns"""
    builtins = get_builtin_variables()
    missing_variables = []

    for variable in variables:
        # Skip built-in and special variables
        if variable.lower() in builtins or variable.lower() in ['link', 'url']:
            continue
        
        if variable not in variable_mapping:
            missing_variables.append(variable)
            continue
        
        mapped_column = variable_mapping[variable]
        if mapped_column not in df_columns:
            missing_variables.append(variable)

    return len(missing_variables) == 0, missing_variables


# ==================== PREVIEW ====================

def preview_substitution(message: str, df: pd.DataFrame,
                         variable_mapping: Dict[str, str],
                         num_samples: int = 3,
                         link_url: str = None) -> List[Dict]:
    """
    Generate preview of personalized messages for sample contacts
    """
    previews = []
    sample_df = df.head(min(num_samples, len(df)))

    for idx, row in sample_df.iterrows():
        contact_data = row.to_dict()
        substituted = personalize_message(
            message, contact_data, variable_mapping, 
            link_url=link_url
        )

        previews.append({
            'original': message,
            'substituted': substituted,
            'contact': contact_data.get('instagram', contact_data.get('name', f'Contact {idx + 1}'))
        })

    return previews


def get_message_uniqueness_score(message: str) -> Dict:
    """
    Calculate how unique each sent message will be (anti-spam score)
    
    Higher score = more variation = less likely to be flagged as spam
    
    Args:
        message: Message template with variables and spin syntax
    
    Returns:
        Dict with score (0-100), spin_groups, variables, recommendations
    """
    score = 0
    recommendations = []
    
    # Check for spin syntax
    spin_groups = detect_spin_groups(message)
    num_spins = len(spin_groups)
    total_options = sum(g['num_options'] for g in spin_groups)
    
    if num_spins > 0:
        score += min(30, num_spins * 10)  # Up to 30 points for spin variety
        score += min(20, total_options * 3)  # Up to 20 points for total options
    else:
        recommendations.append("Agrega {opción1|opción2|opción3} para variar cada mensaje")
    
    # Check for variables
    variables = detect_variables(message)
    num_vars = len(variables)
    
    if num_vars > 0:
        score += min(30, num_vars * 10)  # Up to 30 points for personalization
    else:
        recommendations.append("Usa %name% u otras variables para personalizar")
    
    # Check for built-in dynamic variables
    builtins = get_builtin_variables()
    builtin_used = [v for v in variables if v.lower() in builtins]
    if builtin_used:
        score += 10  # Bonus for dynamic built-ins
    else:
        recommendations.append("Usa %greeting% o %emoji% para variación dinámica")
    
    # Message length bonus
    if len(message) > 100:
        score += 10
    
    # Calculate possible unique combinations
    combinations = 1
    for g in spin_groups:
        combinations *= g['num_options']
    
    return {
        'score': min(100, score),
        'level': 'Alto' if score >= 70 else 'Medio' if score >= 40 else 'Bajo',
        'spin_groups': num_spins,
        'total_spin_options': total_options,
        'variables_used': num_vars,
        'possible_combinations': combinations,
        'recommendations': recommendations
    }


# ==================== HELPERS ====================

def get_missing_variable_info(variables: List[str], df_columns: List[str],
                               variable_mapping: Dict[str, str]) -> Dict:
    """Get detailed information about missing or unmapped variables"""
    builtins = get_builtin_variables()
    missing = []
    unmapped = []

    for variable in variables:
        if variable.lower() in builtins or variable.lower() in ['link', 'url']:
            continue
        
        if variable not in variable_mapping:
            unmapped.append(variable)
        else:
            mapped_column = variable_mapping[variable]
            if mapped_column not in df_columns:
                missing.append({'variable': variable, 'mapped_to': mapped_column})

    return {
        'missing': missing,
        'unmapped': unmapped,
        'available_columns': df_columns,
        'builtin_variables': list(builtins.keys())
    }


if __name__ == "__main__":
    print("Variable Substitution & Spin Syntax Demo")
    print("=" * 60)
    
    # Demo message with all features
    message = """%greeting% %name% %emoji%

{Vi tu perfil|Me gustó tu contenido|Estuve viendo tu trabajo} y {me pareció genial|me encantó lo que haces|me llamó mucho la atención}.

{Trabajo en|Soy parte de|Represento a} una empresa de %industry% y {creo que podríamos colaborar|me gustaría proponerte algo|tengo una idea que te puede interesar}.

{¿Te gustaría saber más?|¿Qué opinas?|¿Te interesa que hablemos?}

%closing%"""

    print("\nTemplate:")
    print(message)
    
    # Simulate contact data
    contact = {'name': 'María', 'industry': 'marketing digital'}
    mapping = {'name': 'name', 'industry': 'industry'}
    
    print("\n\nGenerated messages (3 variations):")
    print("-" * 60)
    for i in range(3):
        result = personalize_message(message, contact, mapping)
        print(f"\nVariación {i+1}:")
        print(result)
        print()
    
    # Uniqueness score
    score = get_message_uniqueness_score(message)
    print(f"\nAnti-spam score: {score['score']}/100 ({score['level']})")
    print(f"Combinaciones posibles: {score['possible_combinations']}")
    print(f"Recomendaciones: {score['recommendations']}")
