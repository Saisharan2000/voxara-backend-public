"""
Debug script to test search functionality directly.
"""
import asyncio
from uuid import UUID
from api.services.embedding_service import EmbeddingService
from api.services.search_engine import SearchEngine
from core.database.connection import get_supabase_client

async def main():
    # Initialize services
    supabase = get_supabase_client()
    embedding_service = EmbeddingService()
    search_engine = SearchEngine(supabase_client=supabase)
    
    # Use existing test user from database
    users = supabase.table('users').select('id').limit(1).execute()
    if not users.data:
        print("[ERROR] No users in database")
        return
    
    test_user_id = users.data[0]['id']
    print(f"Using test user: {test_user_id}")
    
    # Create knowledge node with embedding
    content = 'Python is a programming language for web development.'
    embedding = embedding_service.generate_embedding(content)
    
    print(f"Generated embedding: {len(embedding)} dimensions")
    
    # Insert node
    try:
        result = supabase.table('knowledge_nodes').insert({
            'user_id': test_user_id,
            'content': content,
            'node_type': 'note',
            'embedding': embedding
        }).execute()
        
        node_id = result.data[0]['id']
        print(f"[OK] Node created: {node_id}")
        
        # Verify node exists with embedding
        check = supabase.table('knowledge_nodes').select('id, embedding').eq('id', node_id).execute()
        has_embedding = check.data[0].get('embedding') is not None
        print(f"Node has embedding: {has_embedding}")
        
        # Try to search for it
        print("\n--- Testing Search ---")
        search_query = 'What is Python?'
        
        # Test semantic search directly
        semantic_results = await search_engine.semantic_search(
            query=search_query,
            user_id=UUID(test_user_id),
            limit=10
        )
        print(f"Semantic search: {len(semantic_results)} results")
        if semantic_results:
            print(f"  Top result score: {semantic_results[0]['score']:.3f}")
            print(f"  Top result content: {semantic_results[0]['content'][:50]}...")
        
        # Test hybrid search
        hybrid_results = await search_engine.hybrid_search(
            query=search_query,
            user_id=UUID(test_user_id),
            limit=10
        )
        print(f"Hybrid search: {len(hybrid_results)} results")
        if hybrid_results:
            print(f"  Top result score: {hybrid_results[0]['score']:.3f}")
        
        # Cleanup
        supabase.table('knowledge_nodes').delete().eq('id', node_id).execute()
        print(f"\n[OK] Cleaned up node {node_id}")
        
    except Exception as e:
        print(f"[ERROR] {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(main())
