"""
Quick debug script to test chat endpoint.
"""
import asyncio
from uuid import uuid4
from api.services.embedding_service import EmbeddingService
from core.database.connection import get_supabase_client

async def main():
    # Initialize services
    embedding_service = EmbeddingService()
    supabase = get_supabase_client()
    
    # Create test user
    test_user_id = str(uuid4())
    
    # Create knowledge node with embedding
    content = 'Python is a high-level programming language used for web development.'
    embedding = embedding_service.generate_embedding(content)
    
    print(f"Generated embedding dimension: {len(embedding)}")
    print(f"First 5 values: {embedding[:5]}")
    
    # Insert node
    try:
        result = supabase.table('knowledge_nodes').insert({
            'user_id': test_user_id,
            'content': content,
            'node_type': 'note',
            'embedding': embedding
        }).execute()
        
        print(f"✅ Node created: {result.data[0]['id']}")
        
        # Try to search for it
        search_query = 'What is Python?'
        query_embedding = embedding_service.generate_embedding(search_query)
        
        # Test direct DB query
        nodes = supabase.table('knowledge_nodes').select('id, content').eq('user_id', test_user_id).execute()
        print(f"Found {len(nodes.data)} nodes in DB")
        
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(main())
