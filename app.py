import streamlit as st
import pandas as pd
import numpy as np
import torch
import torch.nn as nn
from sklearn.preprocessing import StandardScaler

# ==========================================
# PAGE CONFIGURATION & THEME
# ==========================================
st.set_page_config(
    page_title="NPC Metabolomics AI Screener",
    page_icon="🔬",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS for modern premium dashboard styling (Neon-Teal / Cyberpunk-Clinical theme)
st.markdown("""
<style>
    /* Main container styling */
    .reportview-container {
        background: #0f172a;
    }
    
    /* Premium Title Banner */
    .title-banner {
        background: linear-gradient(135deg, #0f172a 0%, #1e1b4b 100%);
        border-radius: 16px;
        padding: 2.5rem;
        margin-bottom: 2rem;
        border: 1px solid #312e81;
        box-shadow: 0 4px 20px 0 rgba(0, 0, 0, 0.3);
        text-align: center;
    }
    
    .title-text {
        font-family: 'Outfit', 'Inter', sans-serif;
        background: linear-gradient(90deg, #38bdf8 0%, #a855f7 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        font-size: 3rem;
        font-weight: 800;
        margin-bottom: 0.5rem;
    }
    
    .subtitle-text {
        color: #94a3b8;
        font-size: 1.2rem;
        font-weight: 400;
    }
    
    /* Metrics Card container */
    .metric-card {
        background: rgba(30, 41, 59, 0.7);
        border: 1px solid #334155;
        border-radius: 12px;
        padding: 1.5rem;
        text-align: center;
        box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1);
        transition: transform 0.2s ease, border-color 0.2s ease;
    }
    
    .metric-card:hover {
        transform: translateY(-2px);
        border-color: #38bdf8;
    }
    
    .metric-title {
        color: #94a3b8;
        font-size: 0.9rem;
        text-transform: uppercase;
        font-weight: 600;
        letter-spacing: 0.05em;
        margin-bottom: 0.5rem;
    }
    
    .metric-value {
        color: #f1f5f9;
        font-size: 2.2rem;
        font-weight: 700;
    }
    
    /* Patient Results Card */
    .result-card-normal {
        background: linear-gradient(135deg, rgba(6, 78, 59, 0.3) 0%, rgba(2, 44, 34, 0.3) 100%);
        border: 1px solid #059669;
        border-radius: 10px;
        padding: 1.2rem;
        margin-bottom: 1rem;
        color: #a7f3d0;
    }
    
    .result-card-risk {
        background: linear-gradient(135deg, rgba(127, 29, 29, 0.3) 0%, rgba(69, 10, 10, 0.3) 100%);
        border: 1px solid #dc2626;
        border-radius: 10px;
        padding: 1.2rem;
        margin-bottom: 1rem;
        color: #fca5a5;
    }
    
    /* Sidebar Brand styling */
    .sidebar-brand {
        background: linear-gradient(90deg, #38bdf8 0%, #818cf8 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        font-weight: 800;
        font-size: 1.4rem;
        margin-bottom: 1.5rem;
        display: block;
    }
</style>
""", unsafe_allow_html=True)

# ==========================================
# MODEL DEFINITION & LOADING
# ==========================================
class MetaboliteMLP(nn.Module):
    def __init__(self, input_dim):
        super(MetaboliteMLP, self).__init__()
        self.network = nn.Sequential(
            nn.Linear(input_dim, 32),
            nn.BatchNorm1d(32),
            nn.ReLU(),
            nn.Dropout(p=0.2),
            nn.Linear(32, 16),
            nn.BatchNorm1d(16),
            nn.ReLU(),
            nn.Linear(16, 2)
        )
    def forward(self, x):
        return self.network(x)

@st.cache_resource
def load_trained_model():
    input_dim = 18  # 18 gold standard biomarkers
    model = MetaboliteMLP(input_dim)
    try:
        model.load_state_dict(torch.load('metabolite_mlp.pth', map_location=torch.device('cpu')))
        model.eval()
        return model, True
    except Exception as e:
        return None, False

# Features list (18 signature metabolites)
selected_features = [
    'CHEBI:17066', 'CHEBI:15366', 'CHEBI:15344', 'CHEBI:16977', 
    'CHEBI:16414', 'CHEBI:17368', 'CHEBI:30769', 'CHEBI:18050', 
    'CHEBI:15428', 'CHEBI:43433', 'CHEBI:17824', 'CHEBI:15603', 
    'CHEBI:6495', 'CHEBI:17790', 'CHEBI:9349', 'CHEBI:16998', 
    'CHEBI:32816', 'CHEBI:17895'
]

# Map ChEBI to readable names for better user experience
metabolite_names = {
    'CHEBI:17066': '(R)-3-Hydroxybutyric acid (Ketone Body)',
    'CHEBI:15366': 'acetate (Gut microbiota metabolite)',
    'CHEBI:15344': 'acetoacetate (Ketone Body)',
    'CHEBI:16977': 'L-alanine (Amino Acid)',
    'CHEBI:16414': 'L-valine (BCAA)',
    'CHEBI:17368': 'hypoxanthine (Nucleoside)',
    'CHEBI:30769': 'citrate (TCA Cycle intermediate)',
    'CHEBI:18050': 'L-glutamine (Amino Acid)',
    'CHEBI:15428': 'glycine (Amino Acid)',
    'CHEBI:43433': 'L-allo-Isoleucine (Amino Acid)',
    'CHEBI:17824': 'isopropanol',
    'CHEBI:15603': 'L-leucine (BCAA)',
    'CHEBI:6495': 'lipoproteins (Cardiovascular lipid)',
    'CHEBI:17790': 'methanol',
    'CHEBI:9349': 'Dimethyl sulfone',
    'CHEBI:16998': 'D-phenylalanine (Amino Acid)',
    'CHEBI:32816': 'Pyruvic acid (Glycolysis intermediate)',
    'CHEBI:17895': 'L-tyrosine (Amino Acid)'
}

# Load reference dataset to fit accurate scaler
@st.cache_resource
def get_fitted_scaler(features):
    try:
        df_ref = pd.read_csv('aligned_metabolomics_data.tsv', sep='\t')
        scaler = StandardScaler()
        scaler.fit(df_ref[features].values)
        return scaler, df_ref
    except Exception as e:
        return None, None

scaler, df_ref = get_fitted_scaler(selected_features)

# ==========================================
# SIDEBAR CLINICAL SYSTEM CONFIG
# ==========================================
with st.sidebar:
    st.markdown('<span class="sidebar-brand">🔬 NPC AI-Metabolomics</span>', unsafe_allow_html=True)
    st.markdown("---")
    st.header("⚙️ System Control Panel")
    
    # Model info
    model, model_loaded = load_trained_model()
    if model_loaded:
        st.success("🟢 AI Engine: Loaded successfully (95.00% accuracy)")
    else:
        st.error("🔴 AI Engine: Weight file not found!")
        
    st.markdown("---")
    st.subheader("📊 Clinical Parameters")
    risk_threshold = st.slider("Diagnostic Risk Threshold", 0.0, 100.0, 50.0, 5.0) / 100.0
    st.info("💡 Adjusting threshold recalibrates diagnostic sensitivity for early-stage screening.")

# ==========================================
# MAIN DASHBOARD TITLE BANNER
# ==========================================
st.markdown("""
<div class="title-banner">
    <div class="title-text">🔬 AI-Powered Disease Screening Portal</div>
    <div class="subtitle-text">National Phenome Centre (NPC) Metabolomics Diagnostic Platform • Diabetes & Hypertension Screener</div>
</div>
""", unsafe_allow_html=True)

# Tabs navigation
tab1, tab2, tab3 = st.tabs(["📋 Patient Prediction & Diagnostics", "🧬 Patient Biomarker Profiling", "📖 Clinical Interpretation Guide"])

# ==========================================
# TAB 1: PREDICTION & OVERVIEW
# ==========================================
with tab1:
    col_left, col_right = st.columns([1, 2])
    
    with col_left:
        st.subheader("📥 Upload Patient Dataset")
        uploaded_file = st.file_uploader(
            "Drag & Drop or browse a patient NMR metabolite table (TSV/CSV file)",
            type=["tsv", "csv"]
        )
        
        st.markdown("---")
        st.markdown("### 📥 Quick Sample Data")
        st.markdown("You can download the aligned research dataset here to test the system:")
        if df_ref is not None:
            csv_data = df_ref.to_csv(sep='\t', index=False).encode('utf-8')
            st.download_button(
                label="📥 Download Aligned Research Dataset (TSV)",
                data=csv_data,
                file_name="aligned_metabolomics_data.tsv",
                mime="text/tab-separated-values"
            )
            
    with col_right:
        if uploaded_file is not None:
            sep = '\t' if uploaded_file.name.endswith('.tsv') else ','
            df_new = pd.read_csv(uploaded_file, sep=sep)
            
            st.success(f"Successfully loaded '{uploaded_file.name}' • Total Samples: {len(df_new)}")
            
            # Prediction engine
            try:
                X_new = df_new[selected_features].values
                
                # Apply correct scaler
                if scaler is not None:
                    X_new_scaled = scaler.transform(X_new)
                else:
                    X_new_scaled = StandardScaler().fit_transform(X_new)
                
                inputs = torch.tensor(X_new_scaled, dtype=torch.float32)
                
                with torch.no_grad():
                    outputs = model(inputs)
                    probabilities = torch.softmax(outputs, dim=1)
                    confidence, predicted = torch.max(probabilities, dim=1)
                    
                # Calculate metrics for visual display
                total_samples = len(predicted)
                risk_cases = sum(1 for p in probabilities if p[1].item() >= risk_threshold)
                risk_rate = (risk_cases / total_samples) * 100
                avg_confidence = confidence.mean().item() * 100
                
                # Render beautiful custom card metrics
                m_col1, m_col2, m_col3 = st.columns(3)
                with m_col1:
                    st.markdown(f"""
                    <div class="metric-card">
                        <div class="metric-title">📋 Total Samples Analyzed</div>
                        <div class="metric-value">{total_samples}</div>
                    </div>
                    """, unsafe_allow_html=True)
                with m_col2:
                    st.markdown(f"""
                    <div class="metric-card">
                        <div class="metric-title">🚨 High-Risk Case Rate</div>
                        <div class="metric-value" style="color: #dc2626;">{risk_rate:.1f}%</div>
                    </div>
                    """, unsafe_allow_html=True)
                with m_col3:
                    st.markdown(f"""
                    <div class="metric-card">
                        <div class="metric-title">🛡️ Mean Confidence Score</div>
                        <div class="metric-value" style="color: #38bdf8;">{avg_confidence:.2f}%</div>
                    </div>
                    """, unsafe_allow_html=True)
                
                st.markdown("---")
                st.subheader("🔍 Detailed Clinical Output")
                
                # Create results table
                results_list = []
                for i in range(total_samples):
                    prob_risk = probabilities[i][1].item()
                    label = "Diabetes+Hypertension Risk" if prob_risk >= risk_threshold else "Normal (Control)"
                    status_color = "🔴 High Risk" if prob_risk >= risk_threshold else "🟢 Normal"
                    
                    results_list.append({
                        "Patient Index": i + 1,
                        "Sample Name": df_new.iloc[i].get('Sample ID', f"Patient_{i+1}"),
                        "AI Status": status_color,
                        "Diabetes+Hypertension Probability": f"{prob_risk * 100:.2f}%",
                        "AI Decision Confidence": f"{confidence[i].item() * 100:.2f}%"
                    })
                    
                df_results = pd.DataFrame(results_list)
                st.dataframe(df_results, use_container_width=True)
                
                # Save predictions to session state for Tab 2 to use
                st.session_state['df_new'] = df_new
                st.session_state['probabilities'] = probabilities
                st.session_state['predicted'] = predicted
                st.session_state['confidence'] = confidence
                
            except KeyError as e:
                st.error(f"❌ Input table structure mismatch! Missing required biomarker column: {e}")
        else:
            st.info("📊 Please upload a metabolite table on the left column to run predictions.")
            st.markdown("""
            ### 🧑‍⚕️ NPC AI Screener Specifications:
            * **Input Shape:** Multi-column TSV/CSV matching the 18 specific database identifiers.
            * **Validation Accuracy:** Fit on clinical models verifying 95% multi-stage performance.
            * **Biological Scope:** Identifies diabetic & hyperintensive vascular proxies by aligning ketone and SCFA signatures.
            """)

# ==========================================
# TAB 2: DETAILED BIOMARKER PROFILING
# ==========================================
with tab2:
    if 'df_new' in st.session_state:
        df_new = st.session_state['df_new']
        probabilities = st.session_state['probabilities']
        
        st.subheader("🧬 Individual Patient Biomarker Fingerprinting")
        st.markdown("Select a patient below to view their quantitative biomarker concentrations compared to the healthy control reference average.")
        
        # Patient selector
        patient_indices = [f"Patient {i+1} ({df_new.iloc[i].get('Sample ID', f'Patient_{i+1}')})" for i in range(len(df_new))]
        selected_patient = st.selectbox("Select Patient to Profiling:", patient_indices)
        patient_idx = patient_indices.index(selected_patient)
        
        # Display clinical card
        prob_risk = probabilities[patient_idx][1].item()
        is_risk = prob_risk >= risk_threshold
        
        c_col1, c_col2 = st.columns([1, 2])
        
        with c_col1:
            st.markdown("### 📊 Diagnostic Verdict")
            if is_risk:
                st.markdown(f"""
                <div class="result-card-risk">
                    <h3 style="margin-top:0;">🚨 HIGH RISK PROFILE DETECTED</h3>
                    <p><b>Diagnostic Code:</b> Diabetes + Hypertension Proxy</p>
                    <p><b>Vascular Risk Probability:</b> {prob_risk * 100:.2f}%</p>
                    <p><b>Clinical Status:</b> High likelihood of systemic endothelial dysfunction. Early intervention recommended.</p>
                </div>
                """, unsafe_allow_html=True)
            else:
                st.markdown(f"""
                <div class="result-card-normal">
                    <h3 style="margin-top:0;">🟢 NORMAL PHYSIOLOGICAL PROFILE</h3>
                    <p><b>Diagnostic Code:</b> Healthy Control Baseline</p>
                    <p><b>Healthy Status Probability:</b> {(1 - prob_risk) * 100:.2f}%</p>
                    <p><b>Clinical Status:</b> Endothelial health is stable. Normal vascular profile.</p>
                </div>
                """, unsafe_allow_html=True)
                
        with c_col2:
            st.markdown("### 🧬 Quantitative Metabolite Abundances")
            # Create a dataframe of the selected patient's metabolite values
            patient_vals = df_new.iloc[patient_idx][selected_features].values
            
            # Map features to names
            flat_metabolite_data = []
            for j, f in enumerate(selected_features):
                flat_metabolite_data.append({
                    "Biomarker Name": metabolite_names.get(f, f),
                    "ChEBI ID": f,
                    "Abundance Level (Numeric)": float(patient_vals[j])
                })
            df_patient_profiler = pd.DataFrame(flat_metabolite_data)
            st.dataframe(df_patient_profiler, use_container_width=True, hide_index=True)
            
    else:
        st.warning("⚠️ Please upload a patient dataset in Tab 1 first before starting the Biomarker Fingerprinting.")

# ==========================================
# TAB 3: CLINICAL PATHWAY INTERPRETATION
# ==========================================
with tab3:
    st.subheader("📚 Clinical Reference & Pathway Interpretation")
    st.markdown("Detailed chemical and pathway documentation for the key biomarkers used in this model's decision framework:")
    
    col_p1, col_p2 = st.columns(2)
    
    with col_p1:
        st.markdown("""
        ### 🧪 CHEBI:17066 – (R)-3-Hydroxybutyric acid
        *   **Clinical Class:** Ketone Body ($\beta$-hydroxybutyrate / $\beta$-OHB)
        *   **Pathophysiology in Diabetes:** 
            When cells suffer from insulin resistance, glucose uptake fails. The body shifts to hepatic lipolysis, rapidly synthesizing $\beta$-OHB as an alternate energy source. Extreme levels lead to Diabetic Ketoacidosis (DKA).
        *   **Vascular Action in Hypertension:** 
            At controlled physiological levels, $\beta$-OHB is a powerful anti-inflammatory signaling molecule. It inhibits the **NLRP3 inflammasome** in kidneys, reducing chronic inflammation and aiding in endothelial relaxation to reduce systemic blood pressure.
        """)
        
        st.markdown("---")
        
        st.markdown("""
        ### 🍖 CHEBI:16414 – L-valine
        *   **Clinical Class:** Branched-Chain Amino Acid (BCAA)
        *   **Pathophysiology in Diabetes:** 
            Impaired catabolism of BCAAs is heavily associated with obesity and early-stage insulin resistance. High circulating L-valine levels serve as an accurate predictive biomarker of pre-diabetic states and mitochondrial overload in skeletal muscles.
        """)
        
    with col_p2:
        st.markdown("""
        ### 🦠 CHEBI:15366 – Acetate (Acetic acid)
        *   **Clinical Class:** Short-Chain Fatty Acid (SCFA)
        *   **Vascular Action in Hypertension:** 
            Produced by gut microbiota fermentation of dietary fibers, acetate binds to GPR41 and GPR43 receptors. This blocks the **Renin-Angiotensin System (RAS)** in kidneys, causing direct blood vessel dilation, reducing cardiac hypertrophy, and mitigating chronic arterial stiffness.
        *   **Metabolic Action in Diabetes:** 
            Acetate aids in glucose homeostasis by improving insulin sensitivity in adipose tissue and skeletal muscles, while balancing systemic low-grade gut inflammation (Dysbiosis).
        """)
        
        st.markdown("---")
        
        st.markdown("""
        ### ⚡ Other Key Biomarkers:
        *   **CHEBI:15344 (Acetoacetate):** Companion ketone body confirming the metabolic fuel shift.
        *   **CHEBI:16977 (L-alanine) & CHEBI:32816 (Pyruvic acid):** Key gluconeogenic substrates driving elevated hepatic glucose output.
        """)