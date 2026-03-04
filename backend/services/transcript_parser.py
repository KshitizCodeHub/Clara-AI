"""
Transcript Parser Service for Clara AI.
Rule-based extraction engine that parses demo call and onboarding call
transcripts into structured account data. Zero-cost, no LLM required.
"""

import re
import json
import hashlib
from typing import Optional, List, Dict, Any, Tuple
from datetime import datetime

from backend.models.account import (
    AccountData, ContactInfo, BusinessHours, EmergencyDefinition,
    RoutingRule, IntegrationConfig, TransferConfig,
    DataSource, ConfidenceLevel, BusinessType
)


# ─────────────────────────────────────────────────
# Pattern Libraries
# ─────────────────────────────────────────────────

PHONE_PATTERN = re.compile(
    r'(?:\+?1[-.\s]?)?'
    r'(?:\(?\d{3}\)?[-.\s]?)'
    r'\d{3}[-.\s]?\d{4}'
)

EMAIL_PATTERN = re.compile(
    r'[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}'
)

TIME_PATTERN = re.compile(
    r'(\d{1,2})\s*(?::\s*(\d{2}))?\s*(a\.?m\.?|p\.?m\.?|AM|PM|am|pm)',
    re.IGNORECASE
)

TIMEZONE_PATTERNS = {
    'eastern': 'US/Eastern',
    'est': 'US/Eastern',
    'edt': 'US/Eastern',
    'central': 'US/Central',
    'cst': 'US/Central',
    'cdt': 'US/Central',
    'mountain': 'US/Mountain',
    'mst': 'US/Mountain',
    'mdt': 'US/Mountain',
    'pacific': 'US/Pacific',
    'pst': 'US/Pacific',
    'pdt': 'US/Pacific',
    'arizona': 'US/Arizona',
}

BUSINESS_TYPE_KEYWORDS = {
    BusinessType.FIRE_PROTECTION: ['fire protection', 'fire alarm', 'fire suppression', 'fire extinguisher', 'fire safety'],
    BusinessType.SPRINKLER_ALARM: ['sprinkler', 'alarm', 'fire sprinkler', 'suppression system'],
    BusinessType.ELECTRICAL: ['electric', 'electrical', 'wiring', 'electrician', 'power'],
    BusinessType.HVAC: ['hvac', 'heating', 'cooling', 'air conditioning', 'furnace', 'ventilation'],
    BusinessType.FACILITY_MAINTENANCE: ['facility', 'maintenance', 'building', 'janitorial'],
    BusinessType.PRESSURE_WASHING: ['pressure wash', 'power wash', 'cleaning'],
    BusinessType.PLUMBING: ['plumbing', 'plumber', 'pipe', 'drain'],
    BusinessType.GENERAL_CONTRACTOR: ['contractor', 'general contractor', 'construction'],
}

EMERGENCY_KEYWORDS = [
    'emergency', 'urgent', 'leak', 'flooding', 'fire', 'alarm going off',
    'alarm triggered', 'sprinkler leak', 'water damage', 'no heat',
    'gas leak', 'smoke', 'power outage', 'electrical fire',
    'broken pipe', 'burst pipe', 'carbon monoxide', 'co detector',
    'system down', 'panel down', 'trouble signal', 'tamper alarm',
    'sprinkler head broken', 'water flowing', 'alarm sounding',
]

SERVICE_KEYWORDS = [
    'inspection', 'install', 'installation', 'repair', 'maintenance',
    'service', 'testing', 'monitoring', 'retrofit', 'upgrade',
    'replacement', 'new construction', 'tenant improvement',
    'annual inspection', 'quarterly inspection', 'fire watch',
    'backflow testing', 'hydrostatic test', 'deficiency correction',
    'extinguisher service', 'hood cleaning', 'suppression service',
]

DAYS_OF_WEEK = {
    'monday': 'monday', 'mon': 'monday',
    'tuesday': 'tuesday', 'tue': 'tuesday', 'tues': 'tuesday',
    'wednesday': 'wednesday', 'wed': 'wednesday',
    'thursday': 'thursday', 'thu': 'thursday', 'thur': 'thursday', 'thurs': 'thursday',
    'friday': 'friday', 'fri': 'friday',
    'saturday': 'saturday', 'sat': 'saturday',
    'sunday': 'sunday', 'sun': 'sunday',
}

INTEGRATION_PLATFORMS = [
    'servicetrade', 'service trade',
    'servicetitan', 'service titan',
    'salesforce',
    'quickbooks',
    'jobber',
    'housecall pro', 'housecallpro',
]


class TranscriptParser:
    """
    Rule-based transcript parser that extracts structured data
    from demo call and onboarding call transcripts.
    """

    def __init__(self):
        self.extraction_log: List[Dict[str, Any]] = []

    def _log(self, field: str, value: Any, confidence: str, source: str, context: str = ""):
        """Log an extraction event for debugging and auditability."""
        self.extraction_log.append({
            "timestamp": datetime.utcnow().isoformat(),
            "field": field,
            "value": str(value)[:200],
            "confidence": confidence,
            "source": source,
            "context": context[:300] if context else "",
        })

    def _generate_account_id(self, company_name: str, transcript: str) -> str:
        """Generate a deterministic account ID from company name or transcript hash."""
        if company_name:
            slug = re.sub(r'[^a-z0-9]', '', company_name.lower())
            return f"acct_{slug[:20]}_{hashlib.md5(company_name.encode()).hexdigest()[:6]}"
        return f"acct_{hashlib.md5(transcript[:500].encode()).hexdigest()[:12]}"

    # ─────────────────────────────────────────
    # Core Extraction Methods
    # ─────────────────────────────────────────

    def extract_company_name(self, transcript: str) -> Tuple[Optional[str], ConfidenceLevel]:
        """Extract company name from transcript."""
        text_lower = transcript.lower()

        # Pattern: "company is X", "we are X", "this is X", "calling from X"
        # NOTE: All patterns use re.IGNORECASE since transcript case varies
        patterns = [
            r"(?:company\s+(?:is|name\s+is|called))\s+([A-Z][A-Za-z&'\s]+?)(?:\.|,|\n|$)",
            r"(?:we\s+are|this\s+is|I'm\s+(?:with|from|at)|calling\s+from|work\s+(?:for|at|with))\s+([A-Z][A-Za-z&'\s]+?)(?:\.|,|\n|and\s|$)",
            r"(?:business|company)\s*(?:is\s+)?called\s+([A-Z][A-Za-z&'\s]+?)(?:\.|,|\n|$)",
            r"welcome\s+to\s+([A-Z][A-Za-z&'\s]+?)(?:\.|,|\n|$)",
            r"(?:behalf\s+of|representing|for)\s+([A-Z][A-Za-z&'\s]+?)(?:\.|,|\n|$)",
            r"(?:demo|onboarding|call)\s+(?:call\s+)?(?:with|for)\s+([A-Z][A-Za-z&'\s]+?)(?:\.|,|\n|$)",
        ]

        # Stop words that indicate end of company name
        name_stop_words = ['based', 'located', 'here', 'they', 'we', 'who', 'which', 'that', 'serving', 'operating']

        for pattern in patterns:
            match = re.search(pattern, transcript, re.MULTILINE | re.IGNORECASE)
            if match:
                name = match.group(1).strip()
                # Trim at stop words (e.g. "Acme Fire Protection based in Chicago" → "Acme Fire Protection")
                for stop in name_stop_words:
                    stop_idx = re.search(r'\b' + stop + r'\b', name, re.IGNORECASE)
                    if stop_idx:
                        name = name[:stop_idx.start()].strip()
                # Filter out generic phrases
                generic = ['the', 'a', 'an', 'our', 'my', 'your', 'this', 'that', 'some']
                if name and name.lower().split()[0] not in generic and len(name) > 2:
                    self._log("company_name", name, "inferred", "transcript", match.group(0))
                    return name.strip().rstrip('.').rstrip(','), ConfidenceLevel.INFERRED

        # Try to find from email domains
        emails = EMAIL_PATTERN.findall(transcript)
        for email in emails:
            domain = email.split('@')[1].split('.')[0]
            if domain not in ['gmail', 'yahoo', 'hotmail', 'outlook', 'aol', 'icloud']:
                name = domain.replace('-', ' ').replace('_', ' ').title()
                self._log("company_name", name, "inferred", "email_domain", email)
                return name, ConfidenceLevel.INFERRED

        return None, ConfidenceLevel.UNKNOWN

    def extract_contacts(self, transcript: str, chat_data: str = "", source: DataSource = DataSource.DEMO_CALL) -> List[ContactInfo]:
        """Extract contact information from transcript and chat data."""
        contacts = []

        # Extract from chat data first (usually more structured)
        if chat_data:
            chat_contacts = self._extract_contacts_from_chat(chat_data, source)
            contacts.extend(chat_contacts)

        # Extract phone numbers from transcript
        phones = PHONE_PATTERN.findall(transcript)
        for phone in phones:
            phone_clean = re.sub(r'[^\d+]', '', phone)
            # Avoid duplicates
            if not any(re.sub(r'[^\d]', '', c.phone or '') == re.sub(r'[^\d]', '', phone_clean) for c in contacts):
                contacts.append(ContactInfo(
                    phone=phone,
                    source=source,
                    confidence=ConfidenceLevel.INFERRED,
                ))
                self._log("contact_phone", phone, "inferred", "transcript", "")

        # Extract emails from transcript
        emails = EMAIL_PATTERN.findall(transcript)
        for email in emails:
            if not any(c.email == email for c in contacts):
                contacts.append(ContactInfo(
                    email=email,
                    source=source,
                    confidence=ConfidenceLevel.INFERRED,
                ))
                self._log("contact_email", email, "inferred", "transcript", "")

        # Try to extract names (person who introduces themselves)
        name_patterns = [
            r"(?:my\s+name\s+is|I'm|I\s+am|this\s+is)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})",
            r"(?:speaking\s+with|talk(?:ing)?\s+to)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})",
        ]
        for pattern in name_patterns:
            matches = re.finditer(pattern, transcript)
            for match in matches:
                name = match.group(1).strip()
                if len(name) > 2 and name.lower() not in ['clara', 'the', 'this']:
                    # Attach name to existing unattached contact or create new
                    unattached = [c for c in contacts if not c.name]
                    if unattached:
                        unattached[0].name = name
                    else:
                        contacts.append(ContactInfo(
                            name=name,
                            source=source,
                            confidence=ConfidenceLevel.INFERRED,
                        ))
                    self._log("contact_name", name, "inferred", "transcript", match.group(0))

        # Mark first contact as primary if any exist
        if contacts and not any(c.is_primary for c in contacts):
            contacts[0].is_primary = True

        return contacts

    def _extract_contacts_from_chat(self, chat_data: str, source: DataSource) -> List[ContactInfo]:
        """Extract contacts from structured chat data (typically from Zoom/Teams chat)."""
        contacts = []
        current_contact = ContactInfo(source=source, confidence=ConfidenceLevel.CONFIRMED)
        has_data = False

        for line in chat_data.strip().split('\n'):
            line = line.strip()
            if not line:
                continue

            # Extract content after "From XX :"
            content_match = re.search(r'From\s+\w+\s*:\s*(.+)', line)
            if content_match:
                content = content_match.group(1).strip()
            else:
                content = line

            # Classify the content
            if EMAIL_PATTERN.match(content):
                if current_contact.email and has_data:
                    contacts.append(current_contact)
                    current_contact = ContactInfo(source=source, confidence=ConfidenceLevel.CONFIRMED)
                current_contact.email = content
                has_data = True
                self._log("chat_contact_email", content, "confirmed", "chat_data", line)
            elif PHONE_PATTERN.match(content):
                current_contact.phone = content
                has_data = True
                self._log("chat_contact_phone", content, "confirmed", "chat_data", line)
            elif re.match(r'^[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3}$', content):
                # Looks like a person name
                current_contact.name = content
                has_data = True
                self._log("chat_contact_name", content, "confirmed", "chat_data", line)
            elif re.match(r'^[A-Z&][A-Za-z&\s\'-]+$', content) and len(content) > 3:
                # Looks like a business name
                # Don't store as contact name - might be company
                current_contact.role = f"Contact at {content}"
                has_data = True

        if has_data:
            contacts.append(current_contact)

        return contacts

    def extract_business_type(self, transcript: str) -> Tuple[BusinessType, ConfidenceLevel]:
        """Determine business type from transcript content."""
        text_lower = transcript.lower()
        scores: Dict[BusinessType, int] = {}

        for btype, keywords in BUSINESS_TYPE_KEYWORDS.items():
            score = sum(text_lower.count(kw) for kw in keywords)
            if score > 0:
                scores[btype] = score

        if scores:
            best = max(scores, key=scores.get)
            confidence = ConfidenceLevel.CONFIRMED if scores[best] >= 3 else ConfidenceLevel.INFERRED
            self._log("business_type", best.value, confidence.value, "transcript", f"scores: {scores}")
            return best, confidence

        return BusinessType.OTHER, ConfidenceLevel.UNKNOWN

    def extract_business_hours(self, transcript: str, source: DataSource = DataSource.DEMO_CALL) -> Tuple[Optional[BusinessHours], ConfidenceLevel]:
        """Extract business hours from transcript."""
        text_lower = transcript.lower()

        # Extract timezone
        timezone = None
        for tz_key, tz_val in TIMEZONE_PATTERNS.items():
            if tz_key in text_lower:
                timezone = tz_val
                self._log("timezone", tz_val, "inferred", "transcript", f"found '{tz_key}'")
                break

        # Look for hour patterns
        hours_context_patterns = [
            r'(?:business\s+hours|office\s+hours|open|we\'re\s+open|hours\s+are|hours\s+of\s+operation)[^.]*?(\d{1,2})\s*(?::?\s*(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)\s*(?:to|through|until|-)\s*(\d{1,2})\s*(?::?\s*(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)',
            r'(\d{1,2})\s*(?::?\s*(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)\s*(?:to|through|until|-)\s*(\d{1,2})\s*(?::?\s*(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)\s*(?:business|office|hours)',
        ]

        start_time = None
        end_time = None
        for pattern in hours_context_patterns:
            match = re.search(pattern, text_lower)
            if match:
                groups = match.groups()
                start_h = int(groups[0])
                start_m = groups[1] or '00'
                start_ampm = groups[2].replace('.', '')
                end_h = int(groups[3])
                end_m = groups[4] or '00'
                end_ampm = groups[5].replace('.', '')

                start_time = f"{start_h}:{start_m} {start_ampm.upper()}"
                end_time = f"{end_h}:{end_m} {end_ampm.upper()}"
                self._log("business_hours", f"{start_time}-{end_time}", "inferred", "transcript", match.group(0))
                break

        # Look for day patterns
        mentioned_days = set()
        for day_key, day_val in DAYS_OF_WEEK.items():
            if day_key in text_lower:
                mentioned_days.add(day_val)

        # Common patterns
        if 'monday through friday' in text_lower or 'monday to friday' in text_lower or 'mon-fri' in text_lower:
            mentioned_days = {'monday', 'tuesday', 'wednesday', 'thursday', 'friday'}
        if 'seven days' in text_lower or '7 days' in text_lower:
            mentioned_days = {'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'}

        hours_str = f"{start_time} - {end_time}" if start_time and end_time else None

        if hours_str or timezone or mentioned_days:
            bh = BusinessHours(
                timezone=timezone,
                monday=hours_str if not mentioned_days or 'monday' in mentioned_days else "Closed",
                tuesday=hours_str if not mentioned_days or 'tuesday' in mentioned_days else "Closed",
                wednesday=hours_str if not mentioned_days or 'wednesday' in mentioned_days else "Closed",
                thursday=hours_str if not mentioned_days or 'thursday' in mentioned_days else "Closed",
                friday=hours_str if not mentioned_days or 'friday' in mentioned_days else "Closed",
                saturday=hours_str if 'saturday' in mentioned_days else "Closed",
                sunday=hours_str if 'sunday' in mentioned_days else "Closed",
                source=source,
                confidence=ConfidenceLevel.INFERRED if hours_str else ConfidenceLevel.ASSUMED,
            )
            return bh, bh.confidence

        return None, ConfidenceLevel.UNKNOWN

    def extract_emergency_definitions(self, transcript: str, source: DataSource = DataSource.DEMO_CALL) -> List[EmergencyDefinition]:
        """Extract emergency definitions from transcript."""
        text_lower = transcript.lower()
        definitions = []
        found_keywords = []

        # Find which emergency keywords appear in transcript
        for kw in EMERGENCY_KEYWORDS:
            if kw in text_lower:
                found_keywords.append(kw)

        # Look for explicit emergency definitions
        emergency_context_patterns = [
            r'(?:emergency|emergencies)\s+(?:would\s+be|is|are|includes?|means?|like)\s+([^.]+)',
            r'(?:consider|treat|classify)\s+(?:as\s+)?(?:an?\s+)?emergency[^.]*?(?:if|when)\s+([^.]+)',
            r'(?:if|when)\s+(?:someone|a\s+caller|they)\s+(?:calls?|reports?|says?)\s+(?:about\s+)?(?:a\s+|an\s+)?([^.]*?(?:emergency|urgent|leak|flood|fire|alarm)[^.]*)',
        ]

        examples = []
        for pattern in emergency_context_patterns:
            matches = re.finditer(pattern, text_lower)
            for match in matches:
                examples.append(match.group(1).strip())

        if found_keywords or examples:
            definitions.append(EmergencyDefinition(
                description="Emergency situations as identified from transcript",
                keywords=found_keywords,
                examples=examples if examples else [f"Caller reports: {kw}" for kw in found_keywords[:5]],
                source=source,
                confidence=ConfidenceLevel.INFERRED if examples else ConfidenceLevel.ASSUMED,
            ))
            self._log("emergency_definitions", f"{len(found_keywords)} keywords, {len(examples)} examples",
                      "inferred", "transcript", "")

        return definitions

    def extract_routing_rules(self, transcript: str, source: DataSource = DataSource.DEMO_CALL) -> List[RoutingRule]:
        """Extract call routing rules from transcript."""
        text_lower = transcript.lower()
        rules = []

        # Emergency routing patterns
        emergency_routing_patterns = [
            r'(?:emergency|emergencies)[^.]*?(?:transfer|route|send|forward|connect|dispatch|call|phone\s+tree)\s*(?:to|through)?\s*([^.]+)',
            r'(?:if|when)\s+(?:it\'s|its|there\'s)\s+an?\s+emergency[^.]*?(?:transfer|route|send|call)\s*(?:to)?\s*([^.]+)',
            r'(?:emergency\s+calls?)\s+(?:should|must|need\s+to|go\s+to)\s+([^.]+)',
        ]

        for pattern in emergency_routing_patterns:
            matches = re.finditer(pattern, text_lower)
            for match in matches:
                action_text = match.group(1).strip()
                # Try to extract phone number from action
                phone_match = PHONE_PATTERN.search(action_text)
                phone = phone_match.group(0) if phone_match else None

                rules.append(RoutingRule(
                    condition="Emergency call detected",
                    action=f"Transfer to: {action_text}",
                    transfer_number=phone,
                    fallback_action="Collect caller info (name, number, address) and assure immediate follow-up",
                    priority=100,
                    applies_during="all",
                    source=source,
                    confidence=ConfidenceLevel.INFERRED,
                ))
                self._log("routing_rule_emergency", action_text, "inferred", "transcript", match.group(0))

        # Non-emergency / general routing
        general_routing_patterns = [
            r'(?:non[\s-]?emergency|regular|normal|general)\s+(?:calls?)\s+(?:should|must|can|go\s+to)\s+([^.]+)',
            r'(?:after\s+hours?)[^.]*?(?:transfer|route|send|call|collect)\s*(?:to)?\s*([^.]+)',
        ]

        for pattern in general_routing_patterns:
            matches = re.finditer(pattern, text_lower)
            for match in matches:
                action_text = match.group(1).strip()
                phone_match = PHONE_PATTERN.search(action_text)
                phone = phone_match.group(0) if phone_match else None

                applies = "after_hours" if "after" in match.group(0).lower() else "business_hours"
                rules.append(RoutingRule(
                    condition="Non-emergency call" if "non" in match.group(0).lower() else "After-hours call",
                    action=f"Route to: {action_text}",
                    transfer_number=phone,
                    fallback_action="Collect message and confirm follow-up during business hours",
                    priority=50,
                    applies_during=applies,
                    source=source,
                    confidence=ConfidenceLevel.INFERRED,
                ))
                self._log("routing_rule_general", action_text, "inferred", "transcript", match.group(0))

        # Phone tree / on-call patterns
        phone_tree_patterns = [
            r'(?:phone\s+tree|on[\s-]?call|dispatch)\s*(?:number|line|system)?\s*(?:is|at)?\s*([^.,\n]+)',
        ]
        for pattern in phone_tree_patterns:
            matches = re.finditer(pattern, text_lower)
            for match in matches:
                action_text = match.group(1).strip()
                phone_match = PHONE_PATTERN.search(action_text)
                if phone_match:
                    rules.append(RoutingRule(
                        condition="Emergency requiring dispatch",
                        action=f"Transfer to phone tree/on-call: {phone_match.group(0)}",
                        transfer_number=phone_match.group(0),
                        fallback_action="Apologize and assure caller dispatch will follow up immediately",
                        priority=90,
                        applies_during="all",
                        source=source,
                        confidence=ConfidenceLevel.INFERRED,
                    ))

        return rules

    def extract_integration_constraints(self, transcript: str, source: DataSource = DataSource.DEMO_CALL) -> List[IntegrationConfig]:
        """Extract integration platform mentions and constraints."""
        text_lower = transcript.lower()
        integrations = []

        for platform in INTEGRATION_PLATFORMS:
            if platform in text_lower:
                constraints = []

                # Look for constraints about this platform
                constraint_patterns = [
                    rf'(?:never|don\'t|do\s+not|cannot|shouldn\'t)[^.]*?{platform}[^.]*',
                    rf'{platform}[^.]*?(?:never|don\'t|do\s+not|cannot|shouldn\'t)[^.]*',
                    rf'{platform}[^.]*?(?:constraint|limitation|restriction|rule|exception)[^.]*',
                ]

                for pattern in constraint_patterns:
                    matches = re.finditer(pattern, text_lower)
                    for match in matches:
                        constraints.append(match.group(0).strip())
                        self._log("integration_constraint", match.group(0), "inferred", "transcript", "")

                # Determine if jobs should be created
                create_jobs = True
                if any('never create' in c or "don't create" in c or 'do not create' in c for c in constraints):
                    create_jobs = False

                platform_name = platform.replace(' ', '').title()
                integrations.append(IntegrationConfig(
                    platform=platform_name,
                    enabled=True,
                    create_jobs=create_jobs,
                    constraints=constraints,
                    source=source,
                    confidence=ConfidenceLevel.INFERRED,
                ))

        return integrations

    def extract_services(self, transcript: str) -> List[str]:
        """Extract services offered by the company."""
        text_lower = transcript.lower()
        found = []
        for svc in SERVICE_KEYWORDS:
            if svc in text_lower:
                found.append(svc)
        return list(set(found))

    def extract_address(self, transcript: str) -> Optional[str]:
        """Extract office/business address from transcript."""
        # Look for address patterns
        address_patterns = [
            r'(?:address|located\s+at|office\s+(?:is\s+)?at|we\'re\s+at)\s*(?:is\s+)?([^.]+?(?:\d{5}(?:-\d{4})?))',
            r'(\d+\s+[A-Z][a-zA-Z\s]+(?:Street|St|Avenue|Ave|Boulevard|Blvd|Road|Rd|Drive|Dr|Lane|Ln|Way|Court|Ct|Circle|Cir|Place|Pl)[^.]*?\d{5})',
        ]
        for pattern in address_patterns:
            match = re.search(pattern, transcript, re.MULTILINE)
            if match:
                addr = match.group(1).strip()
                self._log("address", addr, "inferred", "transcript", match.group(0))
                return addr
        return None

    def extract_special_instructions(self, transcript: str) -> List[str]:
        """Extract special instructions or constraints mentioned."""
        text_lower = transcript.lower()
        instructions = []

        patterns = [
            r'(?:make\s+sure|important|please\s+note|keep\s+in\s+mind|remember)\s+(?:that\s+)?([^.]+)',
            r'(?:never|always|must\s+always|must\s+never)[^.]+',
            r'(?:one\s+thing|also|another\s+thing)\s+(?:is\s+)?(?:that\s+)?([^.]+)',
        ]

        for pattern in patterns:
            matches = re.finditer(pattern, text_lower)
            for match in matches:
                instruction = match.group(0).strip()
                if len(instruction) > 10 and len(instruction) < 300:
                    instructions.append(instruction)
                    self._log("special_instruction", instruction, "inferred", "transcript", "")

        return instructions[:10]  # Cap at 10

    def extract_transfer_config(self, transcript: str, source: DataSource = DataSource.DEMO_CALL) -> Optional[TransferConfig]:
        """Extract call transfer configuration."""
        text_lower = transcript.lower()

        transfer_number = None
        timeout = 30  # default
        retries = 2   # default

        # Look for transfer numbers
        transfer_patterns = [
            r'(?:transfer|route|send|forward)\s+(?:to|calls?\s+to)\s*([^.]+)',
        ]
        for pattern in transfer_patterns:
            match = re.search(pattern, text_lower)
            if match:
                phone_match = PHONE_PATTERN.search(match.group(1))
                if phone_match:
                    transfer_number = phone_match.group(0)

        # Look for timeout values
        timeout_match = re.search(r'(\d+)\s*(?:seconds?|sec)\s*(?:timeout|before|and\s+then|ring)', text_lower)
        if timeout_match:
            timeout = int(timeout_match.group(1))

        # Look for retry info
        retry_match = re.search(r'(?:try|attempt|retry)\s*(?:up\s+to\s+)?(\d+)\s*times?', text_lower)
        if retry_match:
            retries = int(retry_match.group(1))

        if transfer_number:
            config = TransferConfig(
                transfer_number=transfer_number,
                timeout_seconds=timeout,
                max_retries=retries,
                fallback_action="collect_message",
                source=source,
                confidence=ConfidenceLevel.INFERRED,
            )
            self._log("transfer_config", f"number={transfer_number}, timeout={timeout}s", "inferred", "transcript", "")
            return config

        return None

    def identify_questions_or_unknowns(self, account: AccountData) -> List[str]:
        """Identify what data is missing or uncertain."""
        unknowns = []

        if not account.company_name:
            unknowns.append("Company name could not be determined from transcript")
        if not account.business_hours:
            unknowns.append("Business hours not specified - need to confirm during onboarding")
        elif not account.business_hours.timezone:
            unknowns.append("Timezone not specified - need to confirm during onboarding")
        if not account.emergency_definitions:
            unknowns.append("Emergency definitions not explicitly stated - need to confirm what constitutes an emergency")
        if not account.routing_rules:
            unknowns.append("No explicit routing rules found - need to confirm call routing during onboarding")
        if not account.transfer_config:
            unknowns.append("No transfer numbers identified - need to confirm during onboarding")
        if not account.contacts:
            unknowns.append("No contact information found in transcript")
        if not account.integrations:
            unknowns.append("No third-party integrations mentioned - need to confirm during onboarding")

        return unknowns

    # ─────────────────────────────────────────
    # Main Parse Method
    # ─────────────────────────────────────────

    def parse_demo_transcript(self, transcript: str, chat_data: str = "") -> AccountData:
        """
        Parse a demo call transcript and extract structured account data.
        Only extracts what is explicitly stated - no hallucination.
        """
        self.extraction_log = []
        source = DataSource.DEMO_CALL

        # Extract all fields
        company_name, name_confidence = self.extract_company_name(transcript)
        business_type, type_confidence = self.extract_business_type(transcript)
        contacts = self.extract_contacts(transcript, chat_data, source)
        business_hours, hours_confidence = self.extract_business_hours(transcript, source)
        emergency_defs = self.extract_emergency_definitions(transcript, source)
        routing_rules = self.extract_routing_rules(transcript, source)
        integrations = self.extract_integration_constraints(transcript, source)
        services = self.extract_services(transcript)
        address = self.extract_address(transcript)
        special_instructions = self.extract_special_instructions(transcript)
        transfer_config = self.extract_transfer_config(transcript, source)

        # Build account data
        account = AccountData(
            account_id=self._generate_account_id(company_name or "", transcript),
            company_name=company_name,
            business_type=business_type,
            contacts=contacts,
            business_hours=business_hours,
            emergency_definitions=emergency_defs,
            routing_rules=routing_rules,
            integrations=integrations,
            transfer_config=transfer_config,
            services_offered=services,
            special_instructions=special_instructions,
            data_sources=[DataSource.DEMO_CALL],
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )

        # Identify unknowns
        account.questions_or_unknowns = self.identify_questions_or_unknowns(account)

        # Track assumptions
        assumptions = []
        if business_hours and hours_confidence == ConfidenceLevel.ASSUMED:
            assumptions.append("Business hours were assumed from partial information")
        if business_type != BusinessType.OTHER and type_confidence == ConfidenceLevel.INFERRED:
            assumptions.append(f"Business type '{business_type.value}' inferred from keyword frequency")
        account.assumptions_made = assumptions

        return account

    def parse_onboarding_transcript(self, transcript: str, chat_data: str = "") -> AccountData:
        """
        Parse an onboarding call transcript.
        Similar to demo parsing but with CONFIRMED confidence levels
        since onboarding data is operational-grade.
        """
        self.extraction_log = []
        source = DataSource.ONBOARDING_CALL

        # Extract all fields (same as demo but with onboarding source)
        company_name, _ = self.extract_company_name(transcript)
        business_type, _ = self.extract_business_type(transcript)
        contacts = self.extract_contacts(transcript, chat_data, source)
        business_hours, _ = self.extract_business_hours(transcript, source)
        emergency_defs = self.extract_emergency_definitions(transcript, source)
        routing_rules = self.extract_routing_rules(transcript, source)
        integrations = self.extract_integration_constraints(transcript, source)
        services = self.extract_services(transcript)
        special_instructions = self.extract_special_instructions(transcript)
        transfer_config = self.extract_transfer_config(transcript, source)

        # Promote confidence to CONFIRMED for onboarding data
        if business_hours:
            business_hours.confidence = ConfidenceLevel.CONFIRMED
            business_hours.source = source
        for ed in emergency_defs:
            ed.confidence = ConfidenceLevel.CONFIRMED
            ed.source = source
        for rule in routing_rules:
            rule.confidence = ConfidenceLevel.CONFIRMED
            rule.source = source
        for integ in integrations:
            integ.confidence = ConfidenceLevel.CONFIRMED
            integ.source = source
        if transfer_config:
            transfer_config.confidence = ConfidenceLevel.CONFIRMED
            transfer_config.source = source

        account = AccountData(
            company_name=company_name,
            business_type=business_type,
            contacts=contacts,
            business_hours=business_hours,
            emergency_definitions=emergency_defs,
            routing_rules=routing_rules,
            integrations=integrations,
            transfer_config=transfer_config,
            services_offered=services,
            special_instructions=special_instructions,
            data_sources=[DataSource.ONBOARDING_CALL],
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )

        account.questions_or_unknowns = self.identify_questions_or_unknowns(account)
        return account

    def parse_onboarding_form(self, form_data: Dict[str, Any]) -> AccountData:
        """
        Parse structured onboarding form data into AccountData.
        Form data is structured so confidence is CONFIRMED.
        """
        self.extraction_log = []
        source = DataSource.ONBOARDING_FORM

        contacts = []
        if form_data.get("contact_name") or form_data.get("contact_email") or form_data.get("contact_phone"):
            contacts.append(ContactInfo(
                name=form_data.get("contact_name"),
                email=form_data.get("contact_email"),
                phone=form_data.get("contact_phone"),
                role=form_data.get("contact_role", "Primary"),
                is_primary=True,
                source=source,
                confidence=ConfidenceLevel.CONFIRMED,
            ))

        business_hours = None
        if form_data.get("business_hours"):
            bh = form_data["business_hours"]
            business_hours = BusinessHours(
                timezone=bh.get("timezone"),
                monday=bh.get("monday"),
                tuesday=bh.get("tuesday"),
                wednesday=bh.get("wednesday"),
                thursday=bh.get("thursday"),
                friday=bh.get("friday"),
                saturday=bh.get("saturday", "Closed"),
                sunday=bh.get("sunday", "Closed"),
                source=source,
                confidence=ConfidenceLevel.CONFIRMED,
            )

        emergency_defs = []
        if form_data.get("emergency_definitions"):
            for ed in form_data["emergency_definitions"]:
                emergency_defs.append(EmergencyDefinition(
                    description=ed.get("description", ""),
                    keywords=ed.get("keywords", []),
                    examples=ed.get("examples", []),
                    source=source,
                    confidence=ConfidenceLevel.CONFIRMED,
                ))

        integrations = []
        if form_data.get("integrations"):
            for integ in form_data["integrations"]:
                integrations.append(IntegrationConfig(
                    platform=integ.get("platform", ""),
                    enabled=integ.get("enabled", True),
                    create_jobs=integ.get("create_jobs", True),
                    constraints=integ.get("constraints", []),
                    source=source,
                    confidence=ConfidenceLevel.CONFIRMED,
                ))

        transfer_config = None
        if form_data.get("transfer_config"):
            tc = form_data["transfer_config"]
            transfer_config = TransferConfig(
                transfer_number=tc.get("transfer_number"),
                timeout_seconds=tc.get("timeout_seconds", 30),
                max_retries=tc.get("max_retries", 2),
                fallback_action=tc.get("fallback_action", "collect_message"),
                source=source,
                confidence=ConfidenceLevel.CONFIRMED,
            )

        account = AccountData(
            company_name=form_data.get("company_name"),
            business_type=BusinessType(form_data.get("business_type", "other")),
            contacts=contacts,
            business_hours=business_hours,
            emergency_definitions=emergency_defs,
            integrations=integrations,
            transfer_config=transfer_config,
            services_offered=form_data.get("services_offered", []),
            special_instructions=form_data.get("special_instructions", []),
            data_sources=[DataSource.ONBOARDING_FORM],
        )

        account.questions_or_unknowns = self.identify_questions_or_unknowns(account)
        return account

    def get_extraction_log(self) -> List[Dict[str, Any]]:
        """Return the extraction log for debugging/auditability."""
        return self.extraction_log
