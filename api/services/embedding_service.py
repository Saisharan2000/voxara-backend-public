"""
Embedding Service

Generates vector embeddings using Sentence Transformers (FREE, local).
Part of Track 9 Phase 9.2 - Knowledge Node Service.

Model: paraphrase-multilingual-MiniLM-L12-v2 (384 dimensions, 50+ languages)
Cost: $0 (no API calls, runs locally)
Performance: ~10ms per text on CPU
"""

import logging
from typing import List
from sentence_transformers import SentenceTransformer
import numpy as np

logger = logging.getLogger(__name__)


class EmbeddingService:
    """
    Generate embeddings using Sentence Transformers.
    
    FREE local model with no API costs or rate limits.
    Perfect for MVP - scales to thousands of embeddings.
    """
    
    # Model configuration
    MODEL_NAME = 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'
    EMBEDDING_DIMENSION = 384
    
    def __init__(self):
        """
        Initialize EmbeddingService.
        
        Downloads model on first use (~120MB, cached locally).
        Subsequent initializations are fast (loads from cache).
        """
        self.model = None
        logger.info(f"Loading Sentence Transformers model: {self.MODEL_NAME}")
        
        try:
            self.model = SentenceTransformer(self.MODEL_NAME)
            logger.info(f"Model loaded successfully. Embedding dimension: {self.EMBEDDING_DIMENSION}")
        except Exception as e:
            logger.error(f"Embedding model failed to initialize: {e}")
            raise RuntimeError(f"Embedding model failed to initialize: {e}") from e
    
    def generate_embedding(self, text: str) -> List[float]:
        """
        Generate 384-dimensional embedding for a single text.
        
        Args:
            text: Input text to embed (e.g., transcript, knowledge node content)
        
        Returns:
            List of 384 float values
        
        Performance: ~10ms on CPU, ~2ms on GPU
        
        Example:
            >>> service = EmbeddingService()
            >>> embedding = service.generate_embedding("Machine learning is amazing")
            >>> len(embedding)
            384
        """
        if self.model is None:
            logger.error("Embedding model is not initialized")
            raise RuntimeError("Embedding model is not initialized")
        
        if not text or not text.strip():
            logger.warning("Empty text provided, returning zero vector")
            return [0.0] * self.EMBEDDING_DIMENSION
        
        try:
            # Generate embedding
            embedding = self.model.encode(text, convert_to_numpy=True)
            
            # Convert to list for JSON serialization
            embedding_list = embedding.tolist()
            
            # Validate dimension
            if len(embedding_list) != self.EMBEDDING_DIMENSION:
                raise ValueError(
                    f"Embedding dimension mismatch: expected {self.EMBEDDING_DIMENSION}, "
                    f"got {len(embedding_list)}"
                )
            
            return embedding_list
            
        except Exception as e:
            logger.error(f"Failed to generate embedding: {e}")
            # Return zero vector as fallback
            return [0.0] * self.EMBEDDING_DIMENSION
    
    def generate_embeddings_batch(self, texts: List[str]) -> List[List[float]]:
        """
        Generate embeddings for multiple texts (batch processing).
        
        Args:
            texts: List of texts to embed
        
        Returns:
            List of embeddings (each is 384-dim list)
        
        Performance: Faster than individual calls (uses model's batch processing)
        
        Example:
            >>> service = EmbeddingService()
            >>> texts = ["First document", "Second document", "Third document"]
            >>> embeddings = service.generate_embeddings_batch(texts)
            >>> len(embeddings)
            3
            >>> len(embeddings[0])
            384
        """
        if self.model is None:
            logger.error("Embedding model is not initialized")
            raise RuntimeError("Embedding model is not initialized")
        
        if not texts:
            return []
        
        # Filter out empty texts
        non_empty_texts = [t for t in texts if t and t.strip()]
        
        if not non_empty_texts:
            logger.warning("All texts empty, returning zero vectors")
            return [[0.0] * self.EMBEDDING_DIMENSION] * len(texts)
        
        try:
            # Batch encode (more efficient than individual encodes)
            embeddings = self.model.encode(non_empty_texts, convert_to_numpy=True)
            
            # Convert to list of lists
            embeddings_list = [emb.tolist() for emb in embeddings]
            
            # Validate dimensions
            for i, emb in enumerate(embeddings_list):
                if len(emb) != self.EMBEDDING_DIMENSION:
                    raise ValueError(
                        f"Embedding {i} dimension mismatch: expected {self.EMBEDDING_DIMENSION}, "
                        f"got {len(emb)}"
                    )
            
            return embeddings_list
            
        except Exception as e:
            logger.error(f"Failed to generate batch embeddings: {e}")
            raise RuntimeError(f"Failed to generate batch embeddings: {e}") from e
    
    def calculate_similarity(self, embedding1: List[float], embedding2: List[float]) -> float:
        """
        Calculate cosine similarity between two embeddings.
        
        Args:
            embedding1: First embedding (384-dim)
            embedding2: Second embedding (384-dim)
        
        Returns:
            Similarity score (0.0-1.0, higher = more similar)
        
        Example:
            >>> service = EmbeddingService()
            >>> emb1 = service.generate_embedding("Machine learning")
            >>> emb2 = service.generate_embedding("Deep learning")
            >>> similarity = service.calculate_similarity(emb1, emb2)
            >>> similarity > 0.7  # Should be similar concepts
            True
        """
        if len(embedding1) != self.EMBEDDING_DIMENSION or len(embedding2) != self.EMBEDDING_DIMENSION:
            raise ValueError(
                f"Invalid embedding dimensions. Expected {self.EMBEDDING_DIMENSION}, "
                f"got {len(embedding1)} and {len(embedding2)}"
            )
        
        # Convert to numpy arrays
        vec1 = np.array(embedding1)
        vec2 = np.array(embedding2)
        
        # Calculate cosine similarity
        dot_product = np.dot(vec1, vec2)
        norm1 = np.linalg.norm(vec1)
        norm2 = np.linalg.norm(vec2)
        
        if norm1 == 0 or norm2 == 0:
            return 0.0
        
        similarity = dot_product / (norm1 * norm2)
        
        # Ensure result is in [0, 1] range (cosine similarity can be [-1, 1])
        # For semantic similarity, we use (similarity + 1) / 2 to map to [0, 1]
        # But typically embeddings are in first quadrant, so similarity >= 0
        return max(0.0, min(1.0, float(similarity)))


# ============================================================================
# GLOBAL INSTANCE (SINGLETON PATTERN)
# ============================================================================

_embedding_service_instance = None


def get_embedding_service() -> EmbeddingService:
    """
    Get global EmbeddingService instance (singleton).
    
    Avoids reloading model on every request (expensive operation).
    
    Returns:
        Shared EmbeddingService instance
    """
    global _embedding_service_instance
    
    if _embedding_service_instance is None:
        _embedding_service_instance = EmbeddingService()
    
    return _embedding_service_instance
