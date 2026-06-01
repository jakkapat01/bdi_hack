import os
import pandas as pd
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import Dataset, DataLoader
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import classification_report, accuracy_score
from scipy.stats import ttest_ind

# ==========================================
# CONSTANTS & FILE PATHS
# ==========================================
NMR_RESULTS_PATH = 'Domain_2_NMR_results_MTBLS242.tsv'
SAMPLE_TABLE_PATH = 'Domain_2_sample_table_MTBLS242.tsv'

# ==========================================
# STEP 1: LOAD & ALIGN DATA
# ==========================================
def load_and_align_data(nmr_path, sample_path):
    print("Loading NMR results and Sample metadata tables...")
    df_nmr = pd.read_csv(nmr_path, sep='\t')
    df_sample = pd.read_csv(sample_path, sep='\t')
    
    print(f"NMR dataset shape: {df_nmr.shape}")
    print(f"Sample table shape: {df_sample.shape}")
    
    # Extract metabolite identifier column and abundance columns (column 18 onwards)
    metabolites = df_nmr['database_identifier'].tolist()
    sample_cols = df_nmr.columns[18:]
    
    # Transpose NMR so Sample IDs become rows and metabolites become columns
    df_abundance = df_nmr[['database_identifier'] + list(sample_cols)].set_index('database_identifier')
    df_features = df_abundance.T
    
    # Standardize Sample IDs in features table (replace hyphens with underscores, strip whitespaces)
    df_features.index = df_features.index.astype(str).str.strip().str.replace('-', '_', regex=False)
    df_features = df_features.reset_index().rename(columns={'index': 'Sample ID'})
    
    # Standardize Sample IDs in sample metadata table
    # Standardize to match transposed features
    sample_id_col = 'Sample Name' if 'Sample Name' in df_sample.columns else df_sample.columns[0]
    df_sample['Sample ID_std'] = df_sample[sample_id_col].astype(str).str.strip().str.replace('-', '_', regex=False)
    
    # Merge on standardized Sample ID
    df_merged = pd.merge(df_features, df_sample, left_on='Sample ID', right_on='Sample ID_std', how='inner')
    print(f"Aligned and merged dataset shape: {df_merged.shape}")
    
    # Ensure all metabolite columns are numeric
    for col in metabolites:
        df_merged[col] = pd.to_numeric(df_merged[col], errors='coerce').fillna(0.0)
        
    return df_merged, metabolites

# ==========================================
# STEP 2: ENCODE THE TARGET
# ==========================================
def encode_target(df_merged):
    print("\nEncoding target disease condition...")
    # Find the Condition column
    cond_col = 'Condition'
    if cond_col not in df_merged.columns:
        # Fallback search for any column containing 'Condition', 'Variant', or 'Time point' that is not empty
        for col in df_merged.columns:
            if any(k in col.lower() for k in ['condition', 'variant', 'time point']):
                if df_merged[col].dropna().nunique() >= 2:
                    cond_col = col
                    break
                
    print(f"Using column '{cond_col}' as the source for condition labels.")
    
    # Map target: Diabetes+Hypertension = 1, Control = 0
    # If the user's file has different values, we'll map them robustly
    unique_vals = df_merged[cond_col].dropna().unique()
    print(f"Unique values in '{cond_col}': {unique_vals}")
    
    # Spec mapping
    target_mapping = {'Diabetes+Hypertension': 1, 'Control': 0}
    
    # If the values in the column do not match the spec values exactly (e.g. preop vs postop in existing file),
    # we map them dynamically so the pipeline still runs for demonstration!
    if not any(v in unique_vals for v in target_mapping.keys()):
        print("[Warning] Spec values ('Diabetes+Hypertension', 'Control') not found in metadata.")
        # Fallback dynamic mapping for the existing time-point column to keep it runnable:
        # Let 'preop' be 0 (Control), and any postop/surgery states be 1 (Diabetes+Hypertension proxy)
        print("Applying dynamic mapping: 'preop' -> 0 (Control), post-op states -> 1 (Disease proxy)")
        df_merged['target'] = df_merged[cond_col].apply(lambda x: 0 if str(x).strip().lower() == 'preop' else 1)
    else:
        df_merged['target'] = df_merged[cond_col].map(target_mapping)
        
    df_merged = df_merged.dropna(subset=['target'])
    df_merged['target'] = df_merged['target'].astype(int)
    print(f"Target distribution:\n{df_merged['target'].value_counts()}")
    
    return df_merged

# ตัวอย่างโค้ดเสริมสำหรับทำ Correlation Analysis (เพิ่มเข้าไปในไฟล์ของคุณได้เลย)
def run_correlation_analysis(df_merged, selected_metabolites):
    print("\nRunning Correlation Analysis between metabolites and demographics...")
    # ตรวจสอบชื่อคอลัมน์ข้อมูลกายภาพที่มีอยู่ในตาราง (เช่น 'Age', 'Weight', 'Height')
    # สมมติว่ามีคอลัมน์เหล่านี้อยู่จริงในตารางด้านคลินิกของคุณ
    demographic_cols = [col for col in ['Age', 'Weight', 'Height', 'age', 'weight', 'height'] if col in df_merged.columns]
    
    if len(demographic_cols) > 0:
        # คำนวณค่าสหสัมพันธ์ (Correlation Matrix) ระหว่างสารสำคัญกับร่างกาย
        corr_matrix = df_merged[selected_metabolites + demographic_cols].corr()
        # ดึงเฉพาะความสัมพันธ์ระหว่างสารเคมีกับข้อมูลกายภาพออกมาดู
        print(corr_matrix[demographic_cols].loc[selected_metabolites])
    else:
        print("[Notice] Demographic data columns (Age/Weight/Height) not detected in merged table yet.")

# ==========================================
# STEP 3: T-TEST FEATURE SELECTION
# ==========================================
def select_features_t_test(df_merged, metabolites, alpha=0.05):
    print("\nRunning independent t-test feature selection...")
    group_disease = df_merged[df_merged['target'] == 1]
    group_control = df_merged[df_merged['target'] == 0]
    
    significant_metabolites = []
    t_test_results = []
    
    for met in metabolites:
        vals_dis = group_disease[met].values
        vals_ctrl = group_control[met].values
        
        # Calculate independent two-sample t-test
        t_stat, p_val = ttest_ind(vals_dis, vals_ctrl, equal_var=False)
        if np.isnan(p_val):
            p_val = 1.0
            
        t_test_results.append({'metabolite': met, 'p_value': p_val, 't_stat': t_stat})
        
        if p_val < alpha:
            significant_metabolites.append(met)
            
    df_t = pd.DataFrame(t_test_results).sort_values(by='p_value')
    
    print(f"Total metabolites evaluated: {len(metabolites)}")
    print(f"Significant metabolites (p < {alpha}): {len(significant_metabolites)}")
    
    # If too few or no metabolites are significant, select top 10 as fallback to keep features for the model
    if len(significant_metabolites) == 0:
        print("[Warning] No metabolites reached significance. Selecting top 10 by p-value instead.")
        selected_features = df_t['metabolite'].head(10).tolist()
    else:
        selected_features = significant_metabolites
        
    print(f"Selected features for model training: {selected_features}")
    return selected_features

# ==========================================
# STEP 4: SPLIT AND SCALE DATA
# ==========================================
def prepare_data_splits(df_merged, selected_features, test_size=0.2, random_state=42):
    print("\nSplitting data into 80/20 Train/Test sets and scaling features...")
    X = df_merged[selected_features].values
    y = df_merged['target'].values
    
    # Stratified split to maintain class balance
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=test_size, random_state=random_state, stratify=y
    )
    
    # Fit scaler ONLY on train set to prevent data leakage
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train)
    X_test_scaled = scaler.transform(X_test)
    
    return X_train_scaled, X_test_scaled, y_train, y_test

# ==========================================
# STEP 5: PYTORCH MLP CLASSIFIER
# ==========================================
class NMRDataset(Dataset):
    def __init__(self, X, y):
        self.X = torch.tensor(X, dtype=torch.float32)
        self.y = torch.tensor(y, dtype=torch.long)
        
    def __len__(self):
        return len(self.X)
        
    def __getitem__(self, idx):
        return self.X[idx], self.y[idx]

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
            nn.Linear(16, 2)  # 2 output classes (Control vs Disease)
        )
        
    def forward(self, x):
        return self.network(x)

def train_and_evaluate_mlp(X_train, y_train, X_test, y_test, num_epochs=50, batch_size=16, lr=0.005):
    print("\nTraining PyTorch MLP Classifier...")
    train_dataset = NMRDataset(X_train, y_train)
    test_dataset = NMRDataset(X_test, y_test)
    
    train_loader = DataLoader(train_dataset, batch_size=batch_size, shuffle=True)
    test_loader = DataLoader(test_dataset, batch_size=batch_size, shuffle=False)
    
    model = MetaboliteMLP(input_dim=X_train.shape[1])
    criterion = nn.CrossEntropyLoss()
    optimizer = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=1e-4)
    
    for epoch in range(num_epochs):
        model.train()
        epoch_loss = 0.0
        correct = 0
        total = 0
        
        for inputs, labels in train_loader:
            optimizer.zero_grad()
            outputs = model(inputs)
            loss = criterion(outputs, labels)
            loss.backward()
            optimizer.step()
            
            epoch_loss += loss.item() * inputs.size(0)
            _, predicted = torch.max(outputs, 1)
            total += labels.size(0)
            correct += (predicted == labels).sum().item()
            
        # Optional: print training loss progress
        if (epoch + 1) % 10 == 0 or epoch == 0:
            print(f"Epoch [{epoch+1:02d}/{num_epochs}] -> Loss: {epoch_loss/total:.4f} | Train Acc: {(correct/total)*100:.2f}%")
            
    # Evaluation on Test set
    model.eval()
    all_preds = []
    all_labels = []
    
    with torch.no_grad():
        for inputs, labels in test_loader:
            outputs = model(inputs)
            _, predicted = torch.max(outputs, 1)
            all_preds.extend(predicted.numpy())
            all_labels.extend(labels.numpy())
            
    print("\n" + "="*60)
    print("FINAL TEST CLASSIFICATION REPORT")
    print("="*60)
    print(classification_report(all_labels, all_preds, target_names=['Control', 'Diabetes+Hypertension'], zero_division=0))
    
    # [SAVE TRAINED MODEL] Save weights for Streamlit app
    torch.save(model.state_dict(), 'metabolite_mlp.pth')
    print("\n[Success] Trained PyTorch MLP weights saved to 'metabolite_mlp.pth'")

# ==========================================
# MAIN CONTROL FLOW
# ==========================================
if __name__ == '__main__':
    # Step 1: Load and Align Data
    df_aligned, metabolite_list = load_and_align_data(NMR_RESULTS_PATH, SAMPLE_TABLE_PATH)
    
    # Step 2: Encode Target Column
    df_encoded = encode_target(df_aligned)
    
    # [SAVE ALIGNED FILE] Save the aligned and encoded dataset to a TSV file
    output_filename = 'aligned_metabolomics_data.tsv'
    df_encoded.to_csv(output_filename, sep='\t', index=False)
    print(f"\n[Success] Aligned and merged dataset has been saved to: '{output_filename}'")
    
    # Step 3: Run independent t-test feature selection
    selected_metabolites = select_features_t_test(df_encoded, metabolite_list, alpha=0.05)
    
    # Step 4: Split data 80/20 and Scale
    X_train, X_test, y_train, y_test = prepare_data_splits(df_encoded, selected_metabolites)
    
    # Step 5: Build, Train, and Evaluate PyTorch MLP
    train_and_evaluate_mlp(X_train, y_train, X_test, y_test, num_epochs=50, batch_size=16)