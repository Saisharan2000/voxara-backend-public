"""
Billing Fact Consumer (Slice 12 → Slice 11 Bridge).

Consumes BillingFacts from Slice 12 and feeds them to Slice 11 orchestrator.
"""
from typing import List, Optional
from uuid import UUID
import logging

from api.billing_boundary.models import BillingFact, BillingFactType
from api.jobs.transition_validator import Actor
from api.entitlements.models import SubscriptionState

logger = logging.getLogger(__name__)


class BillingFactConsumer:
    """
    Consumes BillingFacts from Slice 12 and feeds them to Slice 11.
    
    This is the missing link between:
        Slice 12 (facts) → Slice 11 (state transitions)
    """
    
    def __init__(self, orchestrator):
        """
        Initialize billing fact consumer.
        
        Args:
            orchestrator: BillingOrchestrator instance (from Slice 11)
        """
        self.orchestrator = orchestrator
    
    async def consume_facts(self, facts: List[BillingFact]) -> List[dict]:
        """
        Convert BillingFacts into state transition requests.
        
        Args:
            facts: List of billing facts from Slice 12
            
        Returns:
            List of transition results
        """
        results = []
        
        for fact in facts:
            try:
                transition_request = self._fact_to_transition(fact)
                if transition_request:
                    # Send to Slice 11 orchestrator
                    result = await self._request_transition(transition_request)
                    results.append({
                        "fact_id": str(fact.fact_id),
                        "fact_type": fact.fact_type.value,
                        "result": result
                    })
                    logger.info(f"Processed fact {fact.fact_id}: {fact.fact_type.value} → {result}")
                else:
                    logger.warning(f"Unrecognized fact type: {fact.fact_type.value}")
            
            except Exception as e:
                logger.error(f"Failed to process fact {fact.fact_id}: {e}")
                results.append({
                    "fact_id": str(fact.fact_id),
                    "fact_type": fact.fact_type.value,
                    "error": str(e)
                })
        
        return results
    
    def _fact_to_transition(self, fact: BillingFact) -> Optional[dict]:
        """
        Map BillingFactType → SubscriptionState transition.
        
        Mapping:
            PAYMENT_SUCCEEDED       → ACTIVE
            SUBSCRIPTION_CREATED    → ACTIVE
            SUBSCRIPTION_RENEWED    → ACTIVE
            SUBSCRIPTION_CANCELED   → DOWNGRADED (via SYSTEM, not PLATFORM_BILLING)
            REFUND_ISSUED           → LOCKED (via SYSTEM, not PLATFORM_BILLING)
            SUBSCRIPTION_PAST_DUE   → GRACE
            PAYMENT_FAILED          → GRACE
        """
        actor = Actor.PLATFORM_BILLING
        target_state = None
        
        if fact.fact_type in [
            BillingFactType.PAYMENT_SUCCEEDED,
            BillingFactType.SUBSCRIPTION_CREATED,
            BillingFactType.SUBSCRIPTION_RENEWED
        ]:
            target_state = SubscriptionState.ACTIVE
        
        elif fact.fact_type in [
            BillingFactType.PAYMENT_FAILED,
            BillingFactType.SUBSCRIPTION_PAST_DUE
        ]:
            target_state = SubscriptionState.GRACE
        
        elif fact.fact_type == BillingFactType.SUBSCRIPTION_CANCELED:
            target_state = SubscriptionState.DOWNGRADED
            actor = Actor.SYSTEM  # Cancellation is business logic, not payment fact
        
        elif fact.fact_type == BillingFactType.REFUND_ISSUED:
            target_state = SubscriptionState.LOCKED
            actor = Actor.SYSTEM  # Refunds trigger abuse checks
        
        else:
            # Unrecognized fact type, log and skip
            return None
        
        return {
            "user_id": fact.user_id,
            "target_state": target_state,
            "actor": actor,
            "reason": f"BillingFact: {fact.fact_type.value}",
            "fact_id": fact.fact_id,
            "external_event_id": fact.external_event_id,
            "source": fact.source
        }
    
    async def _request_transition(self, transition_request: dict) -> str:
        """
        Request state transition from Slice 11 orchestrator.
        
        Args:
            transition_request: Transition request dict
            
        Returns:
            Result string ("success", "rejected", etc.)
        """
        try:
            from api.jobs.contracts import ReasonCode
            from uuid import UUID
            
            # Extract fields
            user_id = UUID(transition_request['user_id']) if isinstance(transition_request['user_id'], str) else transition_request['user_id']
            target_state = transition_request['target_state']
            actor = transition_request['actor']
            reason = transition_request['reason']
            
            # Build metadata from fact details
            metadata = {
                'fact_id': str(transition_request.get('fact_id', '')),
                'external_event_id': transition_request.get('external_event_id', ''),
                'source': transition_request.get('source', 'platform_billing')
            }
            
            # Call Slice 11 orchestrator
            # Use STRIPE_SYNC as the reason code for all platform billing events
            # (represents synchronization from external billing system)
            result = self.orchestrator.request_transition(
                user_id=user_id,
                target_state=target_state,
                reason_code=ReasonCode.STRIPE_SYNC,
                actor=actor.value if hasattr(actor, 'value') else str(actor),
                correlation_id=str(transition_request.get('fact_id', '')),
                metadata=metadata,
                dry_run=False
            )
            
            logger.info(
                f"Transition requested: user={user_id}, "
                f"target={target_state.value}, actor={actor}, result={result.status}"
            )
            
            return result.status
        
        except Exception as e:
            logger.error(f"Transition request failed: {e}")
            return f"error: {str(e)}"
