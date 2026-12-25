export interface Collection {
  id: string;
  name: string;
  description: string;
  requester_access_role?: "owner" | "member" | "pending" | null;
  member_count: number;
  other_member_email?: string | null;
  other_member_avatar?: string | null;
  connection_code?: string;
  expiry_days?: number;
  created_at: string;
  updated_at: string;
}

export interface CollectionPermission {
  id: string;
  collection_id: string;
  user_id: string;
  user_email?: string | null;
  user_avatar?: string | null;
  role: string;
  created_at: string;
}

export interface DocumentItem {
  document_id: string;
  filename: string;
  status: string;
  created_at: string;
}

export interface DocumentListResponse {
  items: DocumentItem[];
}


export interface CollectionDetailClientProps {
  collectionIdProp?: string;
  onCollectionDeleted?: () => void;
  activeDrawer?: "documents" | "members" | null;
  setActiveDrawer?: (drawer: "documents" | "members" | null) => void;
}
