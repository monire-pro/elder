import { useEffect, useState, useRef } from 'react';
import { db } from './firebase';
import { collection, query, orderBy, onSnapshot, limit } from 'firebase/firestore';
import { Activity, Heart, Clock, User, Bell } from 'lucide-react';
import './index.css'; 
import FamilyManager from './FamilyManager'; 

// Simple notification sound URL
const ALERT_SOUND_URL = "/alert.mp3";

function App() {
  const [alerts, setAlerts] = useState([]);
  const [status, setStatus] = useState("Stable");
  const [pendingDescription, setPendingDescription] = useState("");
  const isFirstLoad = useRef(true); 

  const playSound = () => {
    const audio = new Audio(ALERT_SOUND_URL);
    audio.play().catch(e => console.log("Audio play failed:", e));
  };

  // ✅ FIXED: Smarter Text Extraction & Scrolling
  const handlePrefillClick = (message) => {
    console.log("Button Clicked with message:", message);
    
    // 1. Robust Extraction: Split by ": " and take the last part
    // This handles "Unknown person: ..." OR "Arthur saw: ..."
    let rawDescription = message;
    if (message.includes(": ")) {
        const parts = message.split(": ");
        rawDescription = parts.slice(1).join(": "); // Rejoin in case description has colons
    }
    
    console.log("Extracted Description:", rawDescription);

    // 2. Set state to pass down to FamilyManager
    setPendingDescription(rawDescription);
    
    // 3. Scroll to the form
    // Note: We use a short timeout to ensure state updates first
    setTimeout(() => {
        const formElement = document.getElementById("add-memory-form");
        if (formElement) {
            formElement.scrollIntoView({ behavior: "smooth", block: "center" });
            // Highlight effect
            formElement.style.border = "2px solid #805AD5";
            setTimeout(() => formElement.style.border = "none", 2000);
        } else {
            console.error("Could not find element with id 'add-memory-form'");
        }
    }, 100);
  };

  useEffect(() => {
    const q = query(collection(db, "alerts"), orderBy("timestamp", "desc"), limit(10));
    
    const unsubscribe = onSnapshot(q, (snapshot) => {
      const alertsData = snapshot.docs.map(doc => ({
        id: doc.id,
        ...doc.data()
      }));

      if (!isFirstLoad.current) {
        const hasNewAdditions = snapshot.docChanges().some(change => change.type === 'added');
        if (hasNewAdditions) playSound();
      } else {
        isFirstLoad.current = false;
      }

      setAlerts(alertsData);
      
      if (alertsData.length > 0) {
        const recent = alertsData[0];
        if (recent.type === "CRISIS") setStatus("CRITICAL");
        else if (recent.type === "WANDERING") setStatus("ATTENTION");
        else setStatus("Stable");
      } else {
        setStatus("Stable");
      }
    });

    return () => unsubscribe();
  }, []);

  // Styles (Using Inline for Compatibility)
  const getStatusStyle = () => {
    const base = { padding: '10px 20px', borderRadius: '20px', fontWeight: 'bold', display: 'flex', alignItems: 'center', gap: '10px', border: '1px solid' };
    if (status === 'CRITICAL') return { ...base, backgroundColor: '#FED7D7', color: '#822727', borderColor: '#FEB2B2' };
    if (status === 'ATTENTION') return { ...base, backgroundColor: '#FEEBC8', color: '#C05621', borderColor: '#FBD38D' };
    return { ...base, backgroundColor: '#C6F6D5', color: '#22543D', borderColor: '#9AE6B4' };
  };

  return (
    <div style={{ minHeight: '100vh', backgroundColor: '#F7F9FC', fontFamily: 'sans-serif', padding: '40px' }}>
      <div style={{ maxWidth: '1100px', margin: '0 auto' }}>
        
        {/* HEADER */}
        <header style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '40px', flexWrap: 'wrap', gap: '20px' }}>
          <div>
            <h1 style={{ margin: 0, color: '#2D3748', fontSize: '28px' }}>ElderKeep Family</h1>
            <p style={{ margin: '5px 0 0', color: '#718096' }}>Monitoring: James (Father)</p>
          </div>
          <div style={getStatusStyle()}>
            <Activity size={20} /> 
            <span>{status}</span>
          </div>
        </header>

        {/* STATS GRID */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(250px, 1fr))', gap: '20px', marginBottom: '40px' }}>
          <Card icon={<Heart color="#E53E3E" size={24} />} title="Heart Rate" value="72 bpm" />
          <Card icon={<Clock color="#3182CE" size={24} />} title="Last Active" value="Just now" />
          <Card icon={<User color="#38A169" size={24} />} title="Mood" value="Calm" />
        </div>

        {/* LIVE ALERTS FEED */}
        <div style={{ backgroundColor: 'white', borderRadius: '12px', boxShadow: '0 2px 10px rgba(0,0,0,0.05)', marginBottom: '40px', overflow: 'hidden' }}>
          <div style={{ padding: '20px', borderBottom: '1px solid #eee', backgroundColor: '#FAFAFA' }}>
            <h2 style={{ margin: 0, color: '#4A5568', fontSize: '18px', display: 'flex', alignItems: 'center', gap: '10px' }}>
              <Bell size={18} /> Live Activity Log
            </h2>
          </div>
          
          <div style={{ padding: '20px', display: 'flex', flexDirection: 'column', gap: '15px' }}>
            {alerts.length === 0 ? (
              <p style={{ color: '#A0AEC0', textAlign: 'center', fontStyle: 'italic' }}>No recent activity logged.</p>
            ) : (
              alerts.map(alert => (
                <AlertItem 
                    key={alert.id} 
                    alert={alert} 
                    onPrefill={() => handlePrefillClick(alert.message)} 
                />
              ))
            )}
          </div>
        </div>

        {/* FAMILY MANAGER - Receives the description */}
        <FamilyManager prefillDescription={pendingDescription} />

      </div>
    </div>
  );
}

// --- SUB-COMPONENTS ---

const Card = ({ icon, title, value }) => (
  <div style={{ backgroundColor: 'white', padding: '25px', borderRadius: '12px', boxShadow: '0 2px 10px rgba(0,0,0,0.05)' }}>
    <div style={{ marginBottom: '10px', display: 'flex', justifyContent: 'space-between' }}>
        <div style={{ padding: '8px', backgroundColor: '#F7FAFC', borderRadius: '8px' }}>{icon}</div>
    </div>
    <div style={{ color: '#A0AEC0', fontSize: '13px', fontWeight: 'bold', textTransform: 'uppercase' }}>{title}</div>
    <div style={{ fontSize: '28px', fontWeight: 'bold', color: '#2D3748', marginTop: '5px' }}>{value}</div>
  </div>
);

const AlertItem = ({ alert, onPrefill }) => {
  let borderLeft = "4px solid #4299E1"; // Blue
  let bg = "white";
  let icon = "ℹ️ INFO";

  if (alert.type === 'CRISIS') {
    borderLeft = "4px solid #F56565"; 
    bg = "#FFF5F5";
    icon = "🚨 EMERGENCY";
  } else if (alert.type === 'WANDERING') {
    borderLeft = "4px solid #ED8936"; 
    bg = "#FFFAF0";
    icon = "⚠️ WANDERING";
  } else if (alert.type === 'UNKNOWN_FACE') {
    borderLeft = "4px solid #9F7AEA"; // Purple
    bg = "#FAF5FF";
    icon = "👤 UNKNOWN FACE";
  }

  const timeString = alert.timestamp?.seconds 
    ? new Date(alert.timestamp.seconds * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) 
    : 'Just now';

  return (
    <div style={{ padding: '15px', borderRadius: '8px', borderLeft: borderLeft, backgroundColor: bg, display: 'flex', justifyContent: 'space-between', alignItems: 'center', boxShadow: '0 1px 2px rgba(0,0,0,0.05)' }}>
      <div style={{ flex: 1 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '5px' }}>
            <span style={{ fontWeight: 'bold', color: '#2D3748', fontSize: '14px' }}>{icon}</span>
            <span style={{ fontSize: '12px', color: '#718096', backgroundColor: 'rgba(0,0,0,0.05)', padding: '2px 6px', borderRadius: '4px' }}>{timeString}</span>
        </div>
        <p style={{ margin: 0, color: '#4A5568', fontSize: '15px' }}>{alert.message}</p>
      </div>

      {alert.type === 'UNKNOWN_FACE' && (
        <button 
            onClick={(e) => {
                e.stopPropagation(); // Prevent bubbling
                onPrefill();
            }}
            style={{ 
                padding: '8px 16px', 
                backgroundColor: '#9F7AEA', 
                color: 'white', 
                border: 'none', 
                borderRadius: '6px', 
                cursor: 'pointer', 
                fontSize: '13px', 
                fontWeight: 'bold', 
                whiteSpace: 'nowrap', 
                marginLeft: '10px',
                boxShadow: '0 2px 4px rgba(0,0,0,0.1)'
            }}
        >
            + Add Face
        </button>
      )}
    </div>
  );
};

export default App;